#!/usr/bin/env python3
#
# Copyright 2026 Advanced Micro Devices, Inc.
#
# SPDX-License-Identifier: LGPL-2.1-or-later

"""Tests for fwupdtui."""

import asyncio
import html
import re

import pytest
from textual.widgets import Button, ContentSwitcher, Input, Select, Static, Tree

from fwupdtui import BiosSetting, Fwupd, FwupdTui, GLib, SettingEditor

# some supported version of Textual reads each of these as markup
MARKUP = r"[Fn] \[Fn] :key: [0, 100)"


def make_setting(**kwargs) -> BiosSetting:
    values = {
        "key": "com.example.setting",
        "name": "Network Boot",
        "parent": "Boot/Network",
        "description": "Choose the network boot protocol",
        "current_value": "HTTP",
        "kind": Fwupd.BiosSettingKind.ENUMERATION,
        "read_only": False,
        "possible_values": ["HTTP", "PXE"],
        "lower_bound": 0,
        "upper_bound": 0,
        "scalar_increment": 1,
    }
    values.update(kwargs)
    return BiosSetting(**values)


def get_text(widget: Static) -> str:
    """Return the text shown by a widget."""
    content = widget.render()
    # Textual 0.86.0 to 1.0.0 wrap it in a RichVisual
    return getattr(content, "_renderable", content).plain


def screen_text(app: FwupdTui) -> str:
    """Everything the terminal shows, with any gap as a single space."""
    svg = re.sub(r"<[^>]+>", " ", app.export_screenshot())
    return " ".join(html.unescape(svg).split())


class FakeFwupdObject:
    """Small Python stand-in for objects returned by libfwupd introspection."""

    def __init__(self, *, flags=(), **values):
        self.flags = set(flags)
        self.values = values

    def __getattr__(self, name):
        if name.startswith("get_"):
            return lambda: self.values.get(name.removeprefix("get_"))
        raise AttributeError(name)

    def has_flag(self, flag) -> bool:
        return flag in self.flags


class TestBiosSetting:
    def test_from_fwupd(self) -> None:
        raw = FakeFwupdObject(
            name="NetworkBoot",
            id="com.example.network-boot",
            parent="Boot/Network",
            description="Choose the network boot protocol",
            help_text="HTTP is faster than PXE",
            kind=Fwupd.BiosSettingKind.ENUMERATION,
            current_value="HTTP",
            possible_values=["HTTP", "PXE"],
            read_only=False,
            lower_bound=0,
            upper_bound=0,
            scalar_increment=1,
        )

        setting = BiosSetting.from_fwupd(raw)
        assert setting.key == "com.example.network-boot"
        assert setting.parent == "Boot/Network"
        assert setting.help_text == "HTTP is faster than PXE"
        assert setting.possible_values == ["HTTP", "PXE"]

    def test_from_fwupd_integer(self) -> None:
        raw = FakeFwupdObject(
            name="ThreadCount",
            id="com.example.thread-count",
            kind=Fwupd.BiosSettingKind.INTEGER,
            current_value="16",
            read_only=False,
            lower_bound=1,
            upper_bound=128,
            scalar_increment=1,
        )

        setting = BiosSetting.from_fwupd(raw)
        assert setting.possible_values == []
        assert setting.lower_bound == 1
        assert setting.upper_bound == 128

    def test_from_fwupd_without_new_accessors(self) -> None:
        class LegacySetting(FakeFwupdObject):
            def __getattr__(self, name):
                if name in ("get_parent", "get_help_text"):
                    raise AttributeError(name)
                return super().__getattr__(name)

        raw = LegacySetting(
            flags=(
                (Fwupd.BiosSettingFlags.READABLE, Fwupd.BiosSettingFlags.WRITABLE)
                if hasattr(Fwupd, "BiosSettingFlags")
                else ()
            ),
            name="NetworkBoot",
            kind=Fwupd.BiosSettingKind.ENUMERATION,
            current_value="HTTP",
            possible_values=[],
            read_only=False,
            lower_bound=0,
            upper_bound=0,
            scalar_increment=1,
        )

        setting = BiosSetting.from_fwupd(raw)
        assert setting.parent == ""
        assert setting.help_text == ""
        assert not setting.write_only

    def test_from_fwupd_write_only(self) -> None:
        if not hasattr(Fwupd, "BiosSettingFlags"):
            pytest.skip("Fwupd.BiosSettingFlags not available in typelib")
        raw = FakeFwupdObject(
            flags=(Fwupd.BiosSettingFlags.WRITABLE,),
            name="ppt_limit",
            id="com.amd-wmi-aod.ppt_limit",
            description="PPT limit (uW)",
            kind=Fwupd.BiosSettingKind.INTEGER,
            current_value=None,
            read_only=False,
            lower_bound=15000000,
            upper_bound=230000000,
            scalar_increment=1000,
        )

        setting = BiosSetting.from_fwupd(raw)
        assert setting.write_only
        assert setting.current_value == ""

    def test_from_fwupd_without_flags_accessor(self) -> None:
        class LegacySetting:
            def __init__(self, **values):
                self.values = values

            def __getattr__(self, name):
                if name.startswith("get_"):
                    return lambda: self.values.get(name.removeprefix("get_"))
                raise AttributeError(name)

        raw = LegacySetting(
            name="NetworkBoot",
            kind=Fwupd.BiosSettingKind.ENUMERATION,
            current_value="HTTP",
            possible_values=[],
            read_only=False,
            lower_bound=0,
            upper_bound=0,
            scalar_increment=1,
        )

        setting = BiosSetting.from_fwupd(raw)
        assert not setting.write_only

    def test_enumeration(self) -> None:
        setting = make_setting()
        assert setting.validate("PXE") == "PXE"
        with pytest.raises(ValueError, match="available values"):
            setting.validate("invalid")

    def test_integer(self) -> None:
        setting = make_setting(
            kind=Fwupd.BiosSettingKind.INTEGER,
            current_value="0x10",
            possible_values=[],
            lower_bound=0,
            upper_bound=32,
            scalar_increment=4,
        )
        assert setting.validate("0x10") == "16"
        with pytest.raises(ValueError, match="increment"):
            setting.validate("17")
        with pytest.raises(ValueError, match="between"):
            setting.validate("36")

    def test_string(self) -> None:
        setting = make_setting(
            kind=Fwupd.BiosSettingKind.STRING,
            current_value="fwupd",
            possible_values=[],
            lower_bound=3,
            upper_bound=8,
        )
        assert setting.validate("firmware") == "firmware"
        with pytest.raises(ValueError, match="length"):
            setting.validate("no")


class TestFwupdTui:
    def test_escape_from_bios_selector(self) -> None:
        setting = make_setting()
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                app.show_view("bios-view")
                app.current_key = setting.key
                app.action_edit()
                await pilot.pause()
                assert isinstance(app.screen, SettingEditor)
                await pilot.press("enter")
                await pilot.press("escape")
                assert isinstance(app.screen, SettingEditor)

        asyncio.run(run_test())

    def test_bios_selector_without_current_value(self) -> None:
        setting = make_setting(current_value="", possible_values=["", "PXE"])
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                app.show_view("bios-view")
                app.current_key = setting.key
                app.action_edit()
                await pilot.pause()
                editor = app.screen.query_one("#editor-value", Select)
                assert editor.value not in setting.possible_values
                assert not editor.disabled
                app.pop_screen()
                await pilot.pause()

        asyncio.run(run_test())

    def test_home_keyboard_navigation(self) -> None:
        app = FwupdTui([])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                assert app.focused.id == "home-bios"
                assert app.query_one("#home-bios", Button).variant == "primary"
                await pilot.press("down")
                assert app.focused.id == "home-devices"
                assert app.query_one("#home-bios", Button).variant == "default"
                assert app.query_one("#home-devices", Button).variant == "primary"
                await pilot.press("enter")
                assert app.current_view == "devices-view"
                app.action_home()
                await pilot.press("3")
                assert app.current_view == "security-view"

        asyncio.run(run_test())

    def test_grouping_and_pending_change(self) -> None:
        setting = make_setting()
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                tree = app.query_one("#settings-tree", Tree)
                assert tree.root.children[0].label.plain == "Boot"
                assert tree.root.children[0].children[0].label.plain == "Network"
                app.current_key = setting.key
                app.edit_complete("PXE")
                assert app.pending == {setting.key: "PXE"}
                apply = app.query_one("#apply", Button)
                assert not apply.disabled
                assert apply.display

        asyncio.run(run_test())

    def test_write_only_setting(self) -> None:
        setting = make_setting(
            key="com.amd-wmi-aod.ppt_limit",
            name="ppt_limit",
            description="PPT limit (uW)",
            current_value="",
            kind=Fwupd.BiosSettingKind.STRING,
            possible_values=[],
            lower_bound=0,
            upper_bound=16,
            write_only=True,
        )
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                app.show_view("bios-view")
                app.show_details(setting.key)
                details = get_text(app.query_one("#details", Static))
                assert "write-only" in details
                assert "Current value" not in details
                assert not app.query_one("#edit", Button).disabled
                app.edit_complete("")
                assert app.pending == {setting.key: ""}
                app.edit_complete("65000000")
                assert app.pending == {setting.key: "65000000"}

        asyncio.run(run_test())

    def test_help_text(self) -> None:
        setting = make_setting(
            description="Some description",
            help_text="Some help\n" * 20 + r"The end [Fn] [0, 100) \[Fn]",
        )
        values = (
            "Some description",
            "Current value: HTTP",
            "Pending value: PXE",
            "• HTTP",
            "• PXE",
        )
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(80, 24)) as pilot:
                app.show_view("bios-view")
                app.current_key = setting.key
                app.edit_complete("PXE")
                await pilot.pause()
                shown = screen_text(app)
                for value in values:
                    assert value in shown
                await pilot.press("tab", "end")
                await pilot.wait_for_scheduled_animations()
                assert r"The end [Fn] [0, 100) \[Fn]" in screen_text(app)
                app.show_details(setting.key)
                await pilot.pause()
                shown = screen_text(app)
                for value in values:
                    assert value in shown

        asyncio.run(run_test())

    def test_home_and_device_view(self) -> None:
        parent_id = "1" * 40
        device_id = "0" * 40
        parent = FakeFwupdObject(
            id=parent_id,
            name="System Firmware",
            version="0.5",
        )
        device = FakeFwupdObject(
            id=device_id,
            parent_id=parent_id,
            name="Test Device",
            vendor="ACME",
            version="1.0",
            install_duration=0,
            flashes_left=0,
            flags=[Fwupd.DeviceFlags.UPDATABLE],
        )
        release = FakeFwupdObject(
            name="Test Firmware",
            version="2.0",
            summary="A firmware update",
            size=0,
            install_duration=0,
            flags=[Fwupd.ReleaseFlags.IS_UPGRADE],
        )
        downgrade = FakeFwupdObject(
            version="0.9",
            size=0,
            install_duration=0,
            flags=[Fwupd.ReleaseFlags.IS_DOWNGRADE],
        )

        class Client:
            def get_devices(self):
                return [device, parent]

            def get_releases(self, device_id):
                assert device_id == "0" * 40
                return [release, downgrade]

            def get_remotes(self):
                return []

        app = FwupdTui(client=Client())

        async def run_test() -> None:
            async with app.run_test(size=(80, 24)) as pilot:
                assert app.has_class("compact")
                assert app.has_class("narrow")
                assert app.has_class("short")
                assert app.query_one("#views", ContentSwitcher).current == "home-view"
                await pilot.click("#home-devices")
                assert (
                    app.query_one("#views", ContentSwitcher).current == "devices-view"
                )
                tree = app.query_one("#device-tree", Tree)
                assert tree.root.children[0].label.plain == "System Firmware  0.5"
                assert (
                    tree.root.children[0].children[0].label.plain == "Test Device  1.0"
                )
                app.query_one("#device-search", Input).value = "Test Device"
                await pilot.pause()
                assert tree.root.children[0].label.plain == "System Firmware  0.5"
                assert len(tree.root.children[0].children) == 1
                app.show_device(device_id)
                assert "ACME" in get_text(app.query_one("#device-details", Static))
                update = app.query_one("#release-install", Button)
                assert update.label.plain == "Update"
                assert not update.disabled
                assert update.display
                assert not app.query_one("#device-unlock", Button).display
                assert not app.query_one("#device-activate", Button).display
                assert (
                    app.query_one("#device-verify-update", Button).label.plain
                    == "Store"
                )
                assert update.region.bottom <= app.screen.size.height
                releases = app.query_one("#release-tree", Tree)
                assert releases.root.children[0].label.plain == "2.0  [Update]"
                app.show_release(f"{device_id}:1")
                assert update.label.plain == "Downgrade"

        asyncio.run(run_test())

    def test_security_view(self) -> None:
        attr = FakeFwupdObject(
            appstream_id="org.fwupd.hsi.Test",
            name="Test Protection",
            description="Protects the test device",
            level=Fwupd.SecurityAttrLevel.CRITICAL,
            result=Fwupd.SecurityAttrResult.ENABLED,
            flags=[Fwupd.SecurityAttrFlags.SUCCESS],
        )

        class Client:
            def get_host_security_attrs(self):
                return [attr]

            def get_host_security_events(self, limit):
                assert limit == 10
                return []

            def get_host_security_id(self):
                return "HSI:1"

            def get_devices(self):
                return []

        app = FwupdTui(client=Client())

        async def run_test() -> None:
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.click("#home-security")
                tree = app.query_one("#security-tree", Tree)
                assert tree.root.children[0].label.plain == "HSI-1 Critical"
                assert (
                    tree.root.children[0]
                    .children[0]
                    .label.plain.endswith("Test Protection: Enabled")
                )
                assert "HSI:1" in get_text(app.query_one("#security-summary", Static))

        asyncio.run(run_test())

    def test_bios_setting_markup(self) -> None:
        setting = make_setting(
            name=MARKUP,
            parent=MARKUP,
            description=MARKUP,
            current_value=MARKUP,
            possible_values=[MARKUP],
        )
        app = FwupdTui([setting])

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                app.show_view("bios-view")
                app.pending[setting.key] = MARKUP
                app.show_details(setting.key)
                details = get_text(app.query_one("#details", Static))
                assert details.count(MARKUP) == 6
                app.action_edit()
                await pilot.pause()
                for selector in (".editor-title", "#label"):
                    assert get_text(app.screen.query_one(selector, Static)) == MARKUP

        asyncio.run(run_test())

    def test_device_markup(self) -> None:
        device_id = "0" * 40
        device = FakeFwupdObject(
            id=device_id,
            name=MARKUP,
            vendor=MARKUP,
            issues=[MARKUP],
            install_duration=0,
            flashes_left=0,
        )
        release = FakeFwupdObject(
            name=MARKUP,
            version=MARKUP,
            summary=MARKUP,
            issues=[MARKUP],
            size=0,
            install_duration=0,
        )

        class Client:
            def get_devices(self):
                return [device]

            def get_releases(self, device_id):
                return [release]

            def get_remotes(self):
                return []

        app = FwupdTui(client=Client())

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)) as pilot:
                app.show_view("devices-view")
                details = app.query_one("#device-details", Static)
                app.show_device(device_id)
                assert get_text(details).count(MARKUP) == 3
                app.show_release(f"{device_id}:0")
                assert get_text(details).count(MARKUP) == 4
                app.confirm_release_install()
                await pilot.pause()
                message = app.screen.query(Static).last()
                assert get_text(message).count(MARKUP) == 2

        asyncio.run(run_test())

    def test_security_markup(self) -> None:
        attr = FakeFwupdObject(
            name=MARKUP,
            description=MARKUP,
            plugin=MARKUP,
            level=Fwupd.SecurityAttrLevel.CRITICAL,
        )
        event = FakeFwupdObject(name=MARKUP)
        device = FakeFwupdObject(name=MARKUP, issues=[MARKUP])

        class Client:
            def get_host_security_attrs(self):
                return [attr]

            def get_host_security_events(self, limit):
                return [event]

            def get_host_security_id(self):
                return MARKUP

            def get_devices(self):
                return [device]

        app = FwupdTui(client=Client())

        async def run_test() -> None:
            async with app.run_test(size=(120, 40)):
                app.show_view("security-view")
                app.show_security_attr("security:0")
                for selector, count in (
                    ("#security-summary", 1),
                    ("#security-details", 3),
                    ("#security-events", 3),
                ):
                    text = get_text(app.query_one(selector, Static))
                    assert text.count(MARKUP) == count

        asyncio.run(run_test())

    def test_error_markup(self) -> None:
        def fail(*args):
            raise GLib.Error(MARKUP)

        class Client:
            def __getattr__(self, name):
                return fail

        app = FwupdTui(client=Client())
        app.pending["key"] = "value"

        async def run_test() -> None:
            async with app.run_test(size=(100, 30)):
                app.show_view("bios-view")
                for selector, action in (
                    ("#status", app.load_bios_settings),
                    ("#status", app.action_apply),
                    ("#device-status", app.load_devices),
                    ("#device-status", app.refresh_metadata),
                    ("#device-status", lambda: app.install_local_file("")),
                    ("#security-status", app.load_security),
                ):
                    status = app.query_one(selector, Static)
                    status.update("")
                    action()
                    await app.workers.wait_for_complete()
                    assert MARKUP in get_text(status)

        asyncio.run(run_test())

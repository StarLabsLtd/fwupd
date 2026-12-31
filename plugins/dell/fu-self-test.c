/*
 * Copyright 2026 Sean Rhodes <sean@starlabs.systems>
 *
 * SPDX-License-Identifier: LGPL-2.1-or-later
 */

#include "config.h"

#include "fu-context-private.h"
#include "fu-dell-plugin.h"
#include "fu-plugin-private.h"
#include "fu-security-attrs-private.h"

static FuSecurityAttr *
fu_dell_get_bios_rollback_attr(const gchar *current_value)
{
	gboolean ret;
	g_autoptr(FuContext) ctx = fu_context_new_full(FU_CONTEXT_FLAG_NO_QUIRKS);
	g_autoptr(FuBiosSetting) setting = fu_bios_setting_new(ctx);
	g_autoptr(FuPlugin) plugin = fu_plugin_new_from_gtype(fu_dell_plugin_get_type(), ctx);
	g_autoptr(FuSecurityAttr) attr = NULL;
	g_autoptr(FuSecurityAttrs) attrs = fu_security_attrs_new();
	g_autoptr(GError) error = NULL;

	fu_bios_setting_set_id(setting, "com.dell-wmi-sysman.AllowBiosDowngrade");
	fu_bios_setting_set_kind(setting, FWUPD_BIOS_SETTING_KIND_ENUMERATION);
	fu_bios_setting_add_possible_value(setting, "Disabled");
	fu_bios_setting_add_possible_value(setting, "Enabled");
	fu_bios_setting_set_current_value(setting, current_value);
	ret = fu_context_add_bios_setting(ctx, setting, &error);
	g_assert_no_error(error);
	g_assert_true(ret);

	fu_plugin_runner_add_security_attrs(plugin, attrs);
	attr =
	    fu_security_attrs_get_by_appstream_id(attrs,
						  FWUPD_SECURITY_ATTR_ID_BIOS_ROLLBACK_PROTECTION,
						  NULL);
	g_assert_nonnull(attr);
	return g_steal_pointer(&attr);
}

static void
fu_dell_bios_rollback_downgrade_enabled_func(void)
{
	g_autoptr(FuSecurityAttr) attr = fu_dell_get_bios_rollback_attr("Enabled");
	g_assert_cmpint(fu_security_attr_get_result(attr),
			==,
			FWUPD_SECURITY_ATTR_RESULT_NOT_ENABLED);
	g_assert_false(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_SUCCESS));
	g_assert_true(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_CAN_FIX));
	g_assert_cmpstr(fu_security_attr_get_bios_setting_target_value(attr), ==, "Disabled");
}

static void
fu_dell_bios_rollback_downgrade_disabled_func(void)
{
	g_autoptr(FuSecurityAttr) attr = fu_dell_get_bios_rollback_attr("Disabled");
	g_assert_cmpint(fu_security_attr_get_result(attr), ==, FWUPD_SECURITY_ATTR_RESULT_ENABLED);
	g_assert_true(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_SUCCESS));
}

static void
fu_dell_bios_rollback_unknown_func(void)
{
	g_autoptr(FuSecurityAttr) attr = fu_dell_get_bios_rollback_attr("Other");
	g_assert_cmpint(fu_security_attr_get_result(attr), ==, FWUPD_SECURITY_ATTR_RESULT_UNKNOWN);
	g_assert_false(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_SUCCESS));
	g_assert_true(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_MISSING_DATA));
	g_assert_true(fu_security_attr_has_flag(attr, FWUPD_SECURITY_ATTR_FLAG_CAN_FIX));
	g_assert_cmpstr(fu_security_attr_get_bios_setting_target_value(attr), ==, "Disabled");
}

int
main(int argc, char **argv)
{
	g_test_init(&argc, &argv, NULL);
	g_test_add_func("/fwupd/dell/bios-rollback/downgrade-enabled",
			fu_dell_bios_rollback_downgrade_enabled_func);
	g_test_add_func("/fwupd/dell/bios-rollback/downgrade-disabled",
			fu_dell_bios_rollback_downgrade_disabled_func);
	g_test_add_func("/fwupd/dell/bios-rollback/unknown", fu_dell_bios_rollback_unknown_func);
	return g_test_run();
}

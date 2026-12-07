"""Adds Biometric Attendance > Jamshoro Shift Report to the menu, so Assign
Rights can grant it (page: attendance/jamshoro_shifts.py)."""

from django.db import migrations

MAIN_MENU = "Biometric Attendance"
NAME = "Jamshoro Shift Report"
URI = "/attendance/jamshoro-shift-report"


def add_menu_entry(apps, schema_editor):
    MainMenu = apps.get_model("mainmenu", "MainMenu")
    SubMenu = apps.get_model("submenu", "SubMenuModel")
    if SubMenu.objects.filter(uri=URI).exists():
        return
    main = MainMenu.objects.filter(name=MAIN_MENU).first()
    if main is None:
        # A fresh database without the standard menus (e.g. a test run).
        return
    SubMenu.objects.create(main_menu=main.id, sub_menu=NAME, uri=URI)


def remove_menu_entry(apps, schema_editor):
    apps.get_model("submenu", "SubMenuModel").objects.filter(uri=URI).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("mainmenu", "0001_initial"),
        ("submenu", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_menu_entry, remove_menu_entry),
    ]

"""Copy the addon from this folder into the game, to test it before a release.

Usage:
    python deploy.py                into retail
    python deploy.py ptr            into the retail test realm
    python deploy.py classicbeta    into the classic test realm
    python deploy.py all            into every installed game version

Only the files the game loads are copied. A copy made this way replaces the
one the CurseForge app installed, until the app updates the addon again.

The in-game self-test is copied along with it, as an addon of its own:
AutoAcceptInviteTest. In the game, /aaitest hands the addon pretend invites
and says what it did with each. A release never contains it.
"""
import os
import re
import shutil
import sys

ADDON_NAME = "AutoAcceptInvite"
ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
WOW = r"C:\Program Files (x86)\World of Warcraft"
FILES = ["AutoAcceptInvite.toc", "AutoAcceptInvite.lua", "icon.tga"]

# The in-game self-test: where it is kept here, and the addon it becomes in the game.
TEST_NAME = "AutoAcceptInviteTest"
TEST_DIR = os.path.join(ADDON_DIR, "tests", "ingame")

# What to type, and the game folder it means.
GAMES = {
    "retail": "_retail_",
    "ptr": "_ptr_",
    "xptr": "_xptr_",
    "era": "_classic_era_",
    "anniversary": "_anniversary_",
    "mists": "_classic_",
    "forever": "_forever_",
    "classicbeta": "_classic_beta_",  # a test realm; in December 2026 it carries Forever's next patch
}

INTERFACE_LINE = re.compile(r"^## Interface:.*$", re.M)


def test_toc():
    """The self-test's TOC, listing the same game versions as the addon's own.

    The game leaves an addon out when its TOC does not list the game's version,
    and the addon's TOC is the one kept up to date.
    """
    with open(os.path.join(ADDON_DIR, ADDON_NAME + ".toc"), encoding="utf-8") as toc:
        versions = INTERFACE_LINE.search(toc.read())
    if not versions:
        sys.exit("No '## Interface:' line found in %s.toc. Nothing was copied." % ADDON_NAME)
    with open(os.path.join(TEST_DIR, TEST_NAME + ".toc"), encoding="utf-8") as toc:
        return INTERFACE_LINE.sub(lambda line: versions.group(0), toc.read(), count=1)


def deploy(game):
    addons = os.path.join(WOW, GAMES[game], "Interface", "AddOns")
    if not os.path.isdir(addons):
        print("%-12s not installed, skipped" % game)
        return
    target = os.path.join(addons, ADDON_NAME)
    os.makedirs(target, exist_ok=True)
    for name in FILES:
        shutil.copy2(os.path.join(ADDON_DIR, name), os.path.join(target, name))

    test = os.path.join(addons, TEST_NAME)
    os.makedirs(test, exist_ok=True)
    shutil.copy2(os.path.join(TEST_DIR, TEST_NAME + ".lua"), os.path.join(test, TEST_NAME + ".lua"))
    with open(os.path.join(test, TEST_NAME + ".toc"), "w", encoding="utf-8") as toc:
        toc.write(test_toc())
    print("%-12s %s, and the self-test next to it" % (game, target))


def main():
    asked = sys.argv[1:] or ["retail"]
    games = list(GAMES) if asked == ["all"] else asked
    unknown = [g for g in games if g not in GAMES]
    if unknown:
        sys.exit("Unknown game version: %s. Choose from: %s, all" % (", ".join(unknown), ", ".join(GAMES)))
    for game in games:
        deploy(game)


if __name__ == "__main__":
    main()

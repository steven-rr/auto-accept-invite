"""Run AutoAcceptInvite.lua outside the game and check what it does.

The addon is loaded into a Lua 5.1 runtime where a small stand-in replaces the
game's API. Each check starts from a fresh load, fires the events the game
would fire, and looks at which game functions the addon called.

This checks the addon's own logic. It cannot show that the real game behaves
the way the stand-in does, so it does not replace a test in game. For that
there is the in-game self-test in tests/ingame, which deploy.py copies into the
game: /aaitest there. The self-test's own logic is checked here too.

Needs the `lupa` package:  pip install lupa
Usage:                     python tests/run.py
"""
import os
import sys

from lupa import lua51

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AutoAcceptInvite.lua")
SELF_TEST = os.path.join(ROOT, "tests", "ingame", "AutoAcceptInviteTest.lua")

# The stand-in for the game. `game` holds what a check sets up and what the addon did.
STAND_IN = r"""
game = { calls = {}, printed = {}, frames = {}, in_group = false, in_combat = false,
         role_check_result = true, registered_panels = {} }

local function called(name, ...) table.insert(game.calls, { name = name, args = { ... } }) end

function print(...) table.insert(game.printed, table.concat({ ... }, " ")) end

local methods = {}
function methods:SetScript(name, fn) self.scripts[name] = fn end
function methods:GetScript(name) return self.scripts[name] end
function methods:RegisterEvent(event)
    if not game.known_events[event] then error('Attempt to register unknown event "' .. event .. '"') end
    self.events[event] = true
end
function methods:UnregisterEvent(event) self.events[event] = nil end
function methods:IsEventRegistered(event) return self.events[event] == true end
function methods:CreateFontString()
    local text = game.widget()
    text.parent = self
    return text
end
function methods:SetText(text) self.text = text end
function methods:GetStringWidth() return 100 end
function methods:SetChecked(value) self.checked = value end
function methods:GetChecked() return self.checked end
function methods:Show() self.shown = true; if self.scripts.OnShow then self.scripts.OnShow(self) end end
function methods:Hide() self.shown = false end

function game.widget()
    local w = { scripts = {}, events = {} }
    table.insert(game.frames, w)
    -- Any method the stand-in does not model (SetPoint, SetSize, ...) does nothing.
    return setmetatable(w, { __index = function(_, key) return methods[key] or function() end end })
end

function CreateFrame(kind, name, parent, template)
    local w = game.widget()
    w.kind, w.template = kind, template
    -- As in the game, a frame created with a name is a global of that name.
    if name then _G[name] = w end
    return w
end

function game.fire(event, ...)
    for _, frame in ipairs(game.frames) do
        if frame.events[event] and frame.scripts.OnEvent then frame.scripts.OnEvent(frame, event, ...) end
    end
end

function game.count(name)
    local n = 0
    for _, call in ipairs(game.calls) do if call.name == name then n = n + 1 end end
    return n
end

function game.last(name)
    for i = #game.calls, 1, -1 do if game.calls[i].name == name then return game.calls[i].args end end
end

-- The checkbox whose label starts with the given words, or nil.
function game.checkbox(label)
    for _, text in ipairs(game.frames) do
        -- rawget, because a widget answers any unknown field with a do-nothing function.
        local parent, words = rawget(text, "parent"), rawget(text, "text")
        if parent and rawget(parent, "kind") == "CheckButton" and type(words) == "string"
            and words:sub(1, #label) == label then
            return parent
        end
    end
end

-- What a player's click on a checkbox does: flip it, then run the addon's handler.
function game.click(checkbox)
    checkbox.checked = not checkbox.checked
    checkbox.scripts.OnClick(checkbox)
end

-- Functions every game version has.
SlashCmdList = {}
C_Timer = { After = function(seconds, fn) table.insert(game.timers, fn) end }
game.timers = {}

-- Let the game reach its next frame: timers that were waiting now run.
function game.next_frame()
    local due = game.timers
    game.timers = {}
    for _, fn in ipairs(due) do fn() end
end
function InCombatLockdown() return game.in_combat end
function IsInGroup() return game.in_group end
function AcceptGroup() called("AcceptGroup") end
function StaticPopup_Hide(which) called("StaticPopup_Hide", which) end

-- Queues the player can be waiting in. A check fills these.
game.finder_modes = {}            -- per finder category: "queued", "proposal", "lfgparty", ...
game.battlefields = {}            -- per battlefield slot: "queued", "active", ...
game.sign_ups_waiting = 0         -- sign-ups to premade groups still unanswered

-- The game's own answer to "would accepting an invite take me out of a queue",
-- which every game version has. Any finder state counts except being in a
-- group the finder made; so do waiting sign-ups and battleground queues.
function WillAcceptInviteRemoveQueues()
    called("WillAcceptInviteRemoveQueues")
    for category = 1, 8 do
        local mode = game.finder_modes[category]
        if mode and mode ~= "lfgparty" then return true end
    end
    if game.sign_ups_waiting > 0 then return true end
    for index = 1, 3 do
        if game.battlefields[index] == "queued" then return true end
    end
    return false
end

-- Friends and guild, asked about by GUID. A check fills these tables.
game.friends, game.battle_net_friends, game.guild = {}, {}, {}
C_FriendList = { IsFriend = function(guid) called("C_FriendList.IsFriend", guid); return game.friends[guid] == true end }
C_BattleNet = { GetAccountInfoByGUID = function(guid)
    if game.battle_net_friends[guid] then return { isFriend = true } end
end }
function IsGuildMember(guid) return game.guild[guid] == true end

-- The role check functions and event exist in every game version, as Blizzard's
-- own lists say. Only versions with a dungeon finder have the window.
function GetLFGRoles() return game.roles[1], game.roles[2], game.roles[3], game.roles[4] end
function GetPVPRoles() return game.pvp_roles[1], game.pvp_roles[2], game.pvp_roles[3] end
function GetLFGRoleUpdate() return true, 1, {}, 1, 1, game.battleground_role_check end
function CompleteLFGRoleCheck(accept) called("CompleteLFGRoleCheck", accept); return game.role_check_result end
-- game.ignores_set_roles: the game silently does not take roles an addon sets.
function SetLFGRoles(leader, tank, healer, damage)
    called("SetLFGRoles", leader, tank, healer, damage)
    if not game.ignores_set_roles then game.roles = { leader, tank, healer, damage } end
end
function SetPVPRoles(tank, healer, damage)
    called("SetPVPRoles", tank, healer, damage)
    if not game.ignores_set_roles then game.pvp_roles = { tank, healer, damage } end
end
TANK, HEALER, DAMAGER = "Tank", "Healer", "Damage"
function IsShiftKeyDown() return game.shift == true end

-- The window the game opens when the player signs up for a premade group, as
-- far as the addon touches it. A role the character cannot fill has no button.
game.can_tank, game.can_heal, game.can_damage = true, true, true

local function role_button()
    return { shown = true, IsShown = function(self) return self.shown end,
             CheckButton = { checked = false, GetChecked = function(self) return self.checked end } }
end

function game.new_sign_up_window()
    local window = { hooks = {}, enabled = false, is_open = false,
                     TankButton = role_button(), HealerButton = role_button(), DamagerButton = role_button() }
    function window:HookScript(script, fn) table.insert(self.hooks, fn) end
    window.SignUpButton = {
        IsEnabled = function() return window.enabled end,
        -- The game's own handler: a role is sent when its button is shown and ticked.
        Click = function()
            local function sent(button) return button.shown and button.CheckButton.checked end
            called("ApplyToGroup", sent(window.TankButton), sent(window.HealerButton), sent(window.DamagerButton))
            window.is_open = false
        end,
    }
    return window
end

-- The game's own function: ticks from the role ticks it holds, Sign Up greyed out with none.
function LFGListApplicationDialog_UpdateRoles(window)
    local tank, healer, damage = window.TankButton, window.HealerButton, window.DamagerButton
    tank.shown, healer.shown, damage.shown = game.can_tank, game.can_heal, game.can_damage
    tank.CheckButton.checked, healer.CheckButton.checked, damage.CheckButton.checked =
        game.roles[2], game.roles[3], game.roles[4]
    window.enabled = (tank.shown and tank.CheckButton.checked) or (healer.shown and healer.CheckButton.checked)
        or (damage.shown and damage.CheckButton.checked) or false
end

-- What the player's click on Sign Up in the group list does: the game opens the window.
function game.sign_up()
    local window = LFGListApplicationDialog
    LFGListApplicationDialog_UpdateRoles(window)
    window.is_open = true
    for _, hook in ipairs(window.hooks) do hook(window) end
end

-- The list of premade groups. A click on a group selects it, unless it is a
-- right click; the list's own Sign Up button is greyed out when the selected
-- group cannot be signed up for.
game.now = 100
game.can_sign_up = true
function GetTime() return game.now end

function game.new_group_list()
    LFGListFrame = { SearchPanel = { SignUpButton = { IsEnabled = function() return game.can_sign_up end } } }
    function LFGListSearchEntry_OnClick(entry, button)
        if button ~= "RightButton" then LFGListFrame.SearchPanel.selectedResult = entry.resultID end
    end
    function LFGListSearchPanel_SignUp(list)
        called("LFGListSearchPanel_SignUp", list.selectedResult)
        game.sign_up()
    end
end

-- The game's way for an addon to run its own function after one of the game's:
-- a global one by its name, or one in a table such as C_FriendList. Whoever
-- calls the game's function still gets what it returns.
function hooksecurefunc(where, name, hook)
    if type(where) ~= "table" then where, name, hook = _G, where, name end
    local original = where[name]
    where[name] = function(...)
        local count, results = (function(...) return select("#", ...), { ... } end)(original(...))
        hook(...)
        return unpack(results, 1, count)
    end
end

-- What the in-game self-test reads: who the player is, and who is on the lists
-- that make someone a guild member or a friend. A check fills the lists.
game.me = "Player-1-00000001"
function UnitGUID(unit) if unit == "player" then return game.me end end
game.in_guild = false
game.roster = {}            -- the GUID of each guild member the game lists
function IsInGuild() return game.in_guild end
function GetNumGuildMembers() return #game.roster end
-- As in the game, a member's GUID is one of many values, and the name comes first.
function GetGuildRosterInfo(index)
    local guid = game.roster[index]
    if guid then
        return "Member" .. index, "Rank", 1, 80, "Mage", "Zone", "", "", true, 0, "MAGE", 0, 0, false, false, 0, guid
    end
end
function GuildRoster() called("GuildRoster") end
game.friend_list = {}       -- the GUID of each character on the friends list
C_FriendList.GetNumFriends = function() return #game.friend_list end
C_FriendList.GetFriendInfoByIndex = function(index)
    local guid = game.friend_list[index]
    if guid then return { guid = guid, name = "Friend" .. index, connected = true } end
end
game.battle_net_list = {}   -- per Battle.net friend: { guid =, online =, program =, project = }
BNET_CLIENT_WOW, WOW_PROJECT_ID = "WoW", 1
function BNGetNumFriends() return #game.battle_net_list, 0 end
C_BattleNet.GetFriendAccountInfo = function(index)
    local friend = game.battle_net_list[index]
    if friend then
        return { isFriend = true, gameAccountInfo = { isOnline = friend.online, clientProgram = friend.program,
                 wowProjectID = friend.project, characterName = "Pal" .. index, playerGuid = friend.guid } }
    end
end
function GetBuildInfo() return "12.1.7", "71586", "Dec 1 2026", 120107 end
-- game.popup_on_screen: the popup the player has not answered yet, such as "PARTY_INVITE".
function StaticPopup_Visible(which) if game.popup_on_screen == which then return which end end

-- The game's own description of its events, which "/api" shows. It is loaded
-- only when asked for. game.invite_payload: the values of an invite as this
-- game version documents them. game.no_documentation: it cannot be loaded.
function game.load_documentation()
    if game.no_documentation then return end
    APIDocumentation = { events = {
        { Name = "PlayerLogin", Type = "Event", LiteralName = "PLAYER_LOGIN" },
        { Name = "PartyInviteRequest", Type = "Event", LiteralName = "PARTY_INVITE_REQUEST",
          Payload = game.invite_payload },
    } }
end
C_AddOns = {
    GetAddOnMetadata = function(addon, field) return "1.1.2" end,
    LoadAddOn = function(addon)
        called("C_AddOns.LoadAddOn", addon)
        if addon == "Blizzard_APIDocumentationGenerated" then game.load_documentation() end
    end,
}

-- The player's click on a group in the list.
function game.click_group(id, button)
    LFGListSearchEntry_OnClick({ resultID = id }, button or "LeftButton")
end

function game.setup(flavor)
    game.flavor = flavor
    game.known_events = { PLAYER_LOGIN = true, PARTY_INVITE_REQUEST = true, GROUP_ROSTER_UPDATE = true,
                          LFG_ROLE_CHECK_SHOW = true }
    game.roles = { false, false, false, true }       -- leader, tank, healer, damage
    game.pvp_roles = { false, false, false }         -- tank, healer, damage
    game.battleground_role_check = false
    if flavor == "retail" or flavor == "mists" then
        LFDRoleCheckPopup = { name = "LFDRoleCheckPopup" }
        function StaticPopupSpecial_Hide(frame) called("StaticPopupSpecial_Hide", frame) end
        -- Specializations: game.spec_role is the role of the one being played, nil for none chosen.
        -- As in the game, the index comes from C_SpecializationInfo; there is no plain GetSpecialization.
        game.spec_role = "DAMAGER"
        C_SpecializationInfo = { GetSpecialization = function() return game.spec_role and 2 or nil end }
        function GetSpecializationRole(index) return game.spec_role end
    end
    if flavor == "retail" then
        Settings = {
            RegisterCanvasLayoutCategory = function(panel, name) return { ID = 7, panel = panel, name = name } end,
            RegisterAddOnCategory = function(category) table.insert(game.registered_panels, category.name) end,
            OpenToCategory = function(id) called("Settings.OpenToCategory", id) end,
        }
        LFGInvitePopup = { name = "LFGInvitePopup" }
        -- Retail's own way to load its documentation. Without it, the addon holding it is loaded by name.
        function APIDocumentation_LoadUI() called("APIDocumentation_LoadUI"); game.load_documentation() end
        LFGListApplicationDialog = game.new_sign_up_window()
        game.new_group_list()
        function issecretvalue(value) return value == game.secret end
        -- Retail can have character friends switched off, and says so.
        game.character_friends_enabled = true
        C_FriendList.IsLegacyFriendSystemEnabled = function() return game.character_friends_enabled end
    else
        function InterfaceOptions_AddCategory(panel) table.insert(game.registered_panels, panel.name) end
        function InterfaceOptionsFrame_OpenToCategory(panel) called("InterfaceOptionsFrame_OpenToCategory", panel) end
    end
end
"""

FLAVORS = ("retail", "mists", "era")


# Settings the addon keeps per character; the rest are shared by the account.
PER_CHARACTER = ("role",)


def read(path):
    with open(path, encoding="utf-8") as source:
        return source.read()


def load(flavor, saved=None, addon=None, self_test=False):
    """A fresh game of the given flavor with the addon loaded and the player logged in.

    saved: the settings left from an earlier session, each going to where the
    addon keeps it (the account's or this character's).
    addon: the addon's source to load in place of the file; "" for no addon at all.
    self_test: load the in-game self-test too, as deploy.py installs it next to the addon.
    """
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(STAND_IN)
    game = lua.globals().game
    game.setup(flavor)
    game.invite_payload = lua.table_from([lua.table_from(value) for value in documented(INVITE_ORDER[flavor])])
    if saved is not None:
        lua.globals().AutoAcceptInviteDB = lua.table_from({k: v for k, v in saved.items() if k not in PER_CHARACTER})
        character = {k: v for k, v in saved.items() if k in PER_CHARACTER}
        if character:
            lua.globals().AutoAcceptInviteCharDB = lua.table_from(character)
    lua.execute(read(ADDON) if addon is None else addon)
    if self_test:
        lua.execute(read(SELF_TEST))
    game.fire("PLAYER_LOGIN")
    return lua, game


def printed(game):
    return [game.printed[i] for i in range(1, len(game.printed) + 1)]


# The values the game sends with an invite, in the order each game version sends them. Retail and
# Forever also say whether the inviter is on another shard, which puts the GUID 8th there: both were
# read in game with "/api search partyinviterequest", on 12.1.7 and on 1.60.1. The Classic order, with
# the GUID 7th, is the documented one for Classic Era, Burning Crusade Classic Anniversary and Mists
# of Pandaria Classic, and has not been read in game.
CLASSIC_ORDER = ("name", "isTank", "isHealer", "isDamage", "isNativeRealm",
                 "allowMultipleRoles", "inviterGUID", "questSessionActive")
RETAIL_ORDER = ("name", "isTank", "isHealer", "isDamage", "isNativeRealm", "isCrossShard",
                "allowMultipleRoles", "inviterGUID", "questSessionActive")
INVITE_ORDER = {"retail": RETAIL_ORDER, "mists": CLASSIC_ORDER, "era": CLASSIC_ORDER}


def documented(order):
    """An invite's values the way the game's own documentation lists them, which "/api" shows."""
    kinds = {"name": "cstring", "inviterGUID": "WOWGUID"}  # the rest are true/false
    return [{"Name": name, "Type": kinds.get(name, "bool"), "Nilable": False} for name in order]


def invite(game, inviter="Bob", guid="Player-1-BOB", order=None):
    """An invite arrives, with its values in the order this flavor's game sends them.

    order: another order to send them in, for a game version that is not this flavor's.
    """
    sent = {"name": inviter, "isNativeRealm": True, "inviterGUID": guid}  # the rest are false
    game.fire("PARTY_INVITE_REQUEST", *[sent.get(name, False) for name in order or INVITE_ORDER[game.flavor]])


def join(game):
    game.in_group = True
    game.fire("GROUP_ROSTER_UPDATE")


CHECKS = []


def check(function):
    CHECKS.append(function)
    return function


@check
def loads_and_registers_its_options_panel_on_every_flavor():
    for flavor in FLAVORS:
        lua, game = load(flavor)
        assert game.registered_panels[1] == "AutoAcceptInvite", flavor
        assert lua.globals().SLASH_AUTOACCEPTINVITE1 == "/aai", flavor
        assert printed(game) == [], flavor


@check
def accepts_an_invite_and_says_whose():
    for flavor in FLAVORS:
        lua, game = load(flavor)
        invite(game, "Bob")
        assert game.count("AcceptGroup") == 1, flavor
        assert "accepted invite from Bob." in printed(game)[-1], flavor


@check
def closes_the_invite_popup_only_after_joining():
    lua, game = load("retail")
    invite(game)
    assert game.count("StaticPopup_Hide") == 0, "closing the popup before joining declines the invite"
    game.fire("GROUP_ROSTER_UPDATE")  # the roster changed, but we are not in the group yet
    assert game.count("StaticPopup_Hide") == 0
    join(game)
    assert game.last("StaticPopup_Hide")[1] == "PARTY_INVITE"
    assert game.count("StaticPopupSpecial_Hide") == 1
    join(game)  # later roster changes close nothing
    assert game.count("StaticPopup_Hide") == 1


@check
def does_nothing_when_switched_off():
    lua, game = load("retail", {"disabled": True})
    invite(game)
    join(game)
    assert game.count("AcceptGroup") == 0
    assert game.count("StaticPopup_Hide") == 0
    assert printed(game) == []


@check
def stays_quiet_when_chat_messages_are_off():
    lua, game = load("retail", {"quiet": True})
    invite(game)
    assert game.count("AcceptGroup") == 1
    assert printed(game) == []


@check
def does_not_read_a_secret_inviter_name():
    lua, game = load("retail")
    game.secret = "Bob"
    invite(game, "Bob")
    assert game.count("AcceptGroup") == 1
    assert "accepted invite." in printed(game)[-1]


@check
def slash_command_toggles_and_reports():
    lua, game = load("retail")
    slash = lua.globals().SlashCmdList["AUTOACCEPTINVITE"]
    slash("")
    assert "OFF" in printed(game)[-1]
    invite(game)
    assert game.count("AcceptGroup") == 0
    slash(" ON ")
    assert "ON" in printed(game)[-1]
    invite(game)
    assert game.count("AcceptGroup") == 1
    slash("off")
    assert lua.globals().AutoAcceptInviteDB.disabled is True
    slash("nonsense")
    assert "usage" in printed(game)[-1]


@check
def slash_options_opens_the_panel_but_not_in_combat():
    lua, game = load("retail")
    slash = lua.globals().SlashCmdList["AUTOACCEPTINVITE"]
    slash("options")
    assert game.last("Settings.OpenToCategory")[1] == 7
    game.in_combat = True
    slash("options")
    assert game.count("Settings.OpenToCategory") == 1
    assert "combat" in printed(game)[-1]
    lua, game = load("era")
    lua.globals().SlashCmdList["AUTOACCEPTINVITE"]("options")
    assert game.count("InterfaceOptionsFrame_OpenToCategory") == 2


FRIEND, BATTLE_NET_FRIEND, GUILD_MATE, STRANGER = "Player-1-FRIEND", "Player-1-BNET", "Player-1-GUILD", "Player-1-STRANGER"


def load_with_people(flavor, saved):
    """A fresh game where the player has a friend, a Battle.net friend and a guild mate."""
    lua, game = load(flavor, saved)
    game.friends[FRIEND] = True
    game.battle_net_friends[BATTLE_NET_FRIEND] = True
    game.guild[GUILD_MATE] = True
    return lua, game


@check
def accepts_only_from_the_people_picked_in_the_options():
    wanted = {  # accepted from: friend, Battle.net friend, guild mate, stranger
        None: (True, True, True, True),
        "FRIENDS_GUILD": (True, True, True, False),
        "FRIENDS": (True, True, False, False),
        "GUILD": (False, False, True, False),
    }
    for flavor in FLAVORS:
        for whose, expected in wanted.items():
            got = []
            for guid in (FRIEND, BATTLE_NET_FRIEND, GUILD_MATE, STRANGER):
                lua, game = load_with_people(flavor, {"from": whose} if whose else {})
                invite(game, "Someone", guid)
                got.append(game.count("AcceptGroup") == 1)
            assert tuple(got) == expected, "%s, from %s: %s" % (flavor, whose or "everyone", got)


@check
def finds_the_inviter_wherever_the_game_version_puts_the_guid():
    # A patch can move the GUID, as one did on Retail, and a Classic patch may follow. Whose invite
    # it is must not depend on the GUID's place: every flavor gets both orders, and one with a value
    # more in front of the GUID than any game version sends today.
    one_more = RETAIL_ORDER[:6] + ("somethingAPatchAdds",) + RETAIL_ORDER[6:]
    for flavor in FLAVORS:
        for order in (CLASSIC_ORDER, RETAIL_ORDER, one_more):
            for guid, welcome in ((FRIEND, True), (BATTLE_NET_FRIEND, True), (GUILD_MATE, True), (STRANGER, False)):
                lua, game = load_with_people(flavor, {"from": "FRIENDS_GUILD"})
                invite(game, "Someone", guid, order)
                assert (game.count("AcceptGroup") == 1) == welcome, \
                    "%s, GUID as value %d, from %s" % (flavor, order.index("inviterGUID") + 1, guid)


@check
def does_not_look_up_character_friends_while_retail_has_them_switched_off():
    lua, game = load_with_people("retail", {"from": "FRIENDS"})
    game.character_friends_enabled = False
    invite(game, "Someone", FRIEND)
    assert game.count("C_FriendList.IsFriend") == 0, "the game's own code asks first, and so must the addon"
    assert game.count("AcceptGroup") == 0
    invite(game, "Someone", BATTLE_NET_FRIEND)
    assert game.count("AcceptGroup") == 1, "Battle.net friends still count"


@check
def an_invite_from_someone_left_out_gets_the_normal_popup():
    lua, game = load_with_people("retail", {"from": "GUILD"})
    invite(game, "Stranger", STRANGER)
    join(game)
    assert game.count("AcceptGroup") == 0
    assert game.count("StaticPopup_Hide") == 0, "the popup is the player's to answer"
    assert printed(game) == []


@check
def when_the_game_does_not_say_who_invites_only_everyone_accepts():
    for guid in (None, "a GUID addons may not read"):
        lua, game = load_with_people("retail", {"from": "FRIENDS_GUILD"})
        game.secret = "a GUID addons may not read"
        invite(game, "Someone", guid)
        assert game.count("AcceptGroup") == 0
        assert game.count("C_FriendList.IsFriend") == 0, "such a GUID must not be passed on to the game"

        lua, game = load_with_people("retail", {})
        game.secret = "a GUID addons may not read"
        invite(game, "Someone", guid)
        assert game.count("AcceptGroup") == 1


def queue_up(game, where):
    if where == "dungeon finder":
        game.finder_modes[1] = "queued"
    elif where == "raid finder, about to pop":
        game.finder_modes[3] = "proposal"
    elif where == "battleground":
        game.battlefields[2] = "queued"
    elif where == "premade sign-ups":
        game.sign_ups_waiting = 2


QUEUES = ("dungeon finder", "raid finder, about to pop", "battleground", "premade sign-ups")


@check
def leaves_an_invite_for_the_player_while_they_are_in_a_queue():
    for flavor in ("retail", "mists"):
        for where in QUEUES:
            lua, game = load(flavor)
            queue_up(game, where)
            invite(game, "Bob")
            join(game)
            assert game.count("AcceptGroup") == 0, "%s, %s: accepting would end the queue" % (flavor, where)
            assert game.count("StaticPopup_Hide") == 0, "the popup is the player's to answer"
            assert "left the invite from Bob for you" in printed(game)[-1]


@check
def accepts_as_usual_when_not_in_a_queue():
    lua, game = load("retail")
    game.finder_modes[1] = "lfgparty"  # in a group the finder made, not waiting for one
    game.battlefields[1] = "active"    # inside a battleground, not waiting for one
    invite(game, "Bob")
    assert game.count("AcceptGroup") == 1


@check
def accepts_while_queued_when_the_player_asks_for_that():
    for where in QUEUES:
        lua, game = load("retail", {"evenInQueue": True})
        queue_up(game, where)
        invite(game, "Bob")
        assert game.count("AcceptGroup") == 1, where
        assert game.count("WillAcceptInviteRemoveQueues") == 0, "no need to ask the game then"


@check
def accepts_when_the_game_cannot_say_whether_a_queue_would_end():
    lua, game = load("retail")
    lua.globals().WillAcceptInviteRemoveQueues = None  # a game version without that function
    queue_up(game, "dungeon finder")
    invite(game, "Bob")
    assert game.count("AcceptGroup") == 1


@check
def options_panel_has_the_queue_exception_ticked_until_unticked():
    lua, game = load("retail")
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    box = game.checkbox("Not while I'm in a queue")
    assert box.checked is True
    queue_up(game, "dungeon finder")
    game.click(box)
    assert lua.globals().AutoAcceptInviteDB.evenInQueue is True
    invite(game, "Bob")
    assert game.count("AcceptGroup") == 1


@check
def commands_only_switch_things_on_and_off():
    # Whose invites and which role are picked in the options panel, not typed.
    lua, game = load_with_people("retail", {"from": "GUILD", "role": "TANK"})
    slash = lua.globals().SlashCmdList["AUTOACCEPTINVITE"]
    db = lua.globals().AutoAcceptInviteDB
    for typed in ("from everyone", "from friends", "queue healer", "role spec", "role"):
        slash(typed)
        assert "usage" in printed(game)[-1], typed
        assert (db["from"], db.disabled, db.noAutoQueue) == ("GUILD", None, None), typed
        assert lua.globals().AutoAcceptInviteCharDB.role == "TANK", typed
    slash("on")
    assert "accepting party invites from guild members." in printed(game)[-1], "the switch says whose"
    slash("queue")
    slash("queue")
    assert "ON" in printed(game)[-1] and "as Tank." in printed(game)[-1], "the switch says which role"


@check
def the_first_chat_line_of_each_kind_says_how_to_change_it():
    lua, game = load("retail", {})
    invite(game, "Bob")
    assert printed(game)[-1].endswith("accepted invite from Bob. /aai options to change this.")
    invite(game, "Ann")
    assert printed(game)[-1].endswith("accepted invite from Ann."), "only the first one carries the hint"

    role_check(game)
    assert printed(game)[-1].endswith("accepted the role check as Damage. /aai options to change this.")
    role_check(game)
    assert printed(game)[-1].endswith("accepted the role check as Damage.")

    game.sign_up()
    assert "signed up as Damage. Hold Shift as you sign up" in printed(game)[-1]
    assert printed(game)[-1].endswith("/aai options to change this.")
    game.sign_up()
    assert printed(game)[-1].endswith("signed up as Damage.")


@check
def options_panel_lets_the_player_pick_whose_invites():
    lua, game = load_with_people("retail", {})
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    everyone, both, friends, guild = (game.checkbox(label) for label in
                                      ("Everyone", "Friends and guild members", "Friends only", "Guild members only"))
    db = lua.globals().AutoAcceptInviteDB

    def ticked():
        return (everyone.checked, both.checked, friends.checked, guild.checked)

    assert ticked() == (True, False, False, False), "everyone until a choice is made"
    game.click(guild)
    assert db["from"] == "GUILD" and ticked() == (False, False, False, True)
    invite(game, "Stranger", STRANGER)
    assert game.count("AcceptGroup") == 0
    invite(game, "Guildie", GUILD_MATE)
    assert game.count("AcceptGroup") == 1
    game.click(everyone)
    assert db["from"] is None and ticked() == (True, False, False, False)


def role_check(game):
    game.fire("LFG_ROLE_CHECK_SHOW")


@check
def queues_for_the_player_without_any_setup():
    lua, game = load("retail")
    role_check(game)
    game.sign_up()
    assert game.count("CompleteLFGRoleCheck") == 1 and game.count("ApplyToGroup") == 1


@check
def leaves_role_checks_alone_when_switched_off():
    lua, game = load("retail", {"noAutoQueue": True})
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 0
    assert printed(game) == []


def args(game, name):
    """The arguments of the last call to a game function, as a tuple."""
    last = game.last(name)
    return tuple(last[i] for i in range(1, 5) if last[i] is not None)


@check
def accepts_a_role_check_as_the_current_specializations_role():
    for flavor in ("retail", "mists"):
        lua, game = load(flavor, {})
        game.spec_role = "HEALER"
        game.roles = lua.table_from([True, True, False, False])  # group leader, and a tank tick left from last time
        role_check(game)
        assert args(game, "SetLFGRoles") == (True, False, True, False), "healer only, leader tick untouched"
        assert game.count("SetPVPRoles") == 0, flavor
        assert game.last("CompleteLFGRoleCheck")[1] is True, flavor
        assert "accepted the role check as Healer." in printed(game)[-1], flavor
        assert game.count("StaticPopupSpecial_Hide") == 0, "the game may not have opened the window yet"
        game.next_frame()
        assert game.last("StaticPopupSpecial_Hide")[1].name == "LFDRoleCheckPopup", flavor


@check
def accepts_as_the_role_picked_in_the_options():
    for role, sent, name in (("TANK", (False, True, False, False), "Tank"),
                             ("HEALER", (False, False, True, False), "Healer"),
                             ("DAMAGER", (False, False, False, True), "Damage")):
        lua, game = load("retail", {"role": role})
        game.spec_role = "HEALER" if role != "HEALER" else "TANK"
        role_check(game)
        assert args(game, "SetLFGRoles") == sent, "the picked role, not the specialization's"
        assert "accepted the role check as %s." % name in printed(game)[-1]


@check
def never_accepts_with_a_role_the_game_did_not_take():
    lua, game = load("retail", {"role": "TANK"})
    game.ignores_set_roles = True  # say, a class that cannot tank: the damage tick from last time stays
    role_check(game)
    game.next_frame()
    assert game.count("SetLFGRoles") == 1
    assert game.count("CompleteLFGRoleCheck") == 0, "accepting would queue as damage, not as the picked role"
    assert game.count("StaticPopupSpecial_Hide") == 0
    assert "could not set your role to Tank" in printed(game)[-1]


@check
def with_no_role_picked_and_no_specialization_it_goes_by_the_ticked_roles():
    lua, game = load("retail", {})
    game.spec_role = None
    game.roles = lua.table_from([False, True, False, True])
    role_check(game)
    assert game.count("SetLFGRoles") == 0
    assert "accepted the role check as Tank, Damage." in printed(game)[-1]


@check
def leaves_the_window_open_when_the_game_refuses_the_role_check():
    lua, game = load("retail", {})
    game.role_check_result = False
    role_check(game)
    game.next_frame()
    assert game.count("CompleteLFGRoleCheck") == 1
    assert game.count("StaticPopupSpecial_Hide") == 0
    assert printed(game) == []


@check
def leaves_the_role_check_alone_when_no_role_is_ticked():
    lua, game = load("retail", {})
    game.spec_role = None
    game.roles = lua.table_from([False, False, False, False])
    role_check(game)
    game.next_frame()
    assert game.count("CompleteLFGRoleCheck") == 0, "the game's own Accept button is greyed out with no role"
    assert game.count("StaticPopupSpecial_Hide") == 0
    assert printed(game) == []


@check
def a_battleground_role_check_uses_the_battleground_roles():
    lua, game = load("retail", {})
    game.battleground_role_check = True
    game.spec_role = "TANK"
    role_check(game)
    assert args(game, "SetPVPRoles") == (True, False, False)
    assert game.count("SetLFGRoles") == 0
    assert "accepted the role check as Tank." in printed(game)[-1]

    lua, game = load("retail", {})
    game.battleground_role_check = True
    game.spec_role = None
    role_check(game)  # a dungeon role is ticked, but no battleground role
    assert game.count("CompleteLFGRoleCheck") == 0
    game.pvp_roles = lua.table_from([False, True, False])
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 1
    assert "accepted the role check as Healer." in printed(game)[-1]


def sign_up_window(lua):
    return lua.globals().LFGListApplicationDialog


@check
def leaves_the_sign_up_window_alone_when_switched_off():
    lua, game = load("retail", {"noAutoQueue": True})
    game.sign_up()
    assert game.count("ApplyToGroup") == 0 and game.count("SetLFGRoles") == 0
    assert sign_up_window(lua).is_open is True
    assert printed(game) == []


@check
def signs_up_as_the_current_specializations_role():
    lua, game = load("retail", {})
    game.spec_role = "HEALER"  # the damage tick from last time is still there
    game.sign_up()
    assert args(game, "ApplyToGroup") == (False, True, False)
    assert sign_up_window(lua).is_open is False
    assert "signed up as Healer." in printed(game)[-1]


@check
def signs_up_as_the_role_picked_in_the_options():
    lua, game = load("retail", {"role": "TANK"})
    game.spec_role = "HEALER"
    game.sign_up()
    assert args(game, "ApplyToGroup") == (True, False, False)
    assert "signed up as Tank." in printed(game)[-1]


@check
def leaves_the_sign_up_window_open_for_a_role_the_character_cannot_fill():
    lua, game = load("retail", {"role": "TANK"})
    game.can_tank = False
    game.sign_up()
    assert game.count("ApplyToGroup") == 0, "signing up would send whatever else was ticked"
    assert sign_up_window(lua).is_open is True
    assert "could not set your role to Tank, so the sign-up window is left for you" in printed(game)[-1]


@check
def holding_shift_leaves_the_sign_up_window_alone():
    lua, game = load("retail", {})
    game.spec_role = "HEALER"
    game.shift = True
    game.sign_up()
    assert game.count("ApplyToGroup") == 0 and game.count("SetLFGRoles") == 0
    assert sign_up_window(lua).is_open is True


@check
def with_no_role_to_go_by_it_signs_up_with_the_ticked_roles_or_not_at_all():
    lua, game = load("retail", {})
    game.spec_role = None
    game.roles = lua.table_from([False, True, False, True])
    game.sign_up()
    assert args(game, "ApplyToGroup") == (True, False, True)
    assert "signed up as Tank, Damage." in printed(game)[-1]

    lua, game = load("retail", {})
    game.spec_role = None
    game.roles = lua.table_from([False, False, False, False])
    game.sign_up()
    assert game.count("ApplyToGroup") == 0, "the game greys Sign Up out with no role ticked"
    assert sign_up_window(lua).is_open is True


@check
def signing_up_is_quiet_when_chat_messages_are_off():
    lua, game = load("retail", {"quiet": True})
    game.sign_up()
    assert game.count("ApplyToGroup") == 1
    assert printed(game) == []


def double_click(game, group=7, button="LeftButton", apart=0.2):
    game.click_group(group, button)
    game.now = game.now + apart
    game.click_group(group, button)


@check
def double_clicking_a_group_signs_up_for_it():
    lua, game = load("retail")
    game.spec_role = "HEALER"
    game.click_group(7)
    assert game.count("LFGListSearchPanel_SignUp") == 0, "one click only selects, as always"
    game.now = game.now + 0.2
    game.click_group(7)
    assert game.last("LFGListSearchPanel_SignUp")[1] == 7
    assert args(game, "ApplyToGroup") == (False, True, False)
    assert "signed up as Healer." in printed(game)[-1]
    game.now = game.now + 0.2
    game.click_group(7)
    assert game.count("LFGListSearchPanel_SignUp") == 1, "a third click starts over, it does not sign up again"


@check
def clicks_that_are_not_a_double_click_only_select():
    lua, game = load("retail")
    double_click(game, apart=1.0)  # too slow
    game.now = game.now + 5
    game.click_group(7)
    game.now = game.now + 0.1
    game.click_group(8)  # two different groups
    game.now = game.now + 5
    double_click(game, button="RightButton")  # the right button opens the game's menu
    assert game.count("LFGListSearchPanel_SignUp") == 0


@check
def double_clicking_does_no_more_than_the_sign_up_button_would():
    lua, game = load("retail")
    game.can_sign_up = False  # the game greys Sign Up out, for a group already signed up for, say
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 0

    lua, game = load("retail")
    game.secret = 7  # the game is hiding this group's details from addons
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 0


@check
def double_click_and_queueing_for_the_player_are_switched_separately():
    lua, game = load("retail", {"noDoubleClick": True})
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 0, "switched off, a double-click is just two clicks"
    game.sign_up()  # pressing Sign Up the usual way is still answered
    assert game.count("ApplyToGroup") == 1

    lua, game = load("retail", {"noAutoQueue": True})
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 1, "the double-click still opens the sign-up window"
    assert game.count("ApplyToGroup") == 0 and sign_up_window(lua).is_open is True, "which is left for the player"


@check
def options_panel_has_the_double_click_option_where_there_is_a_group_list():
    lua, game = load("retail")
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    box = game.checkbox("Double-click a group")
    assert box.checked is True, "on until switched off"
    game.click(box)
    assert lua.globals().AutoAcceptInviteDB.noDoubleClick is True
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 0

    for flavor in ("mists", "era"):  # the stand-in gives these no list of premade groups
        lua, game = load(flavor)
        assert game.checkbox("Double-click a group") is None, flavor


@check
def double_clicking_with_shift_opens_the_sign_up_window_and_leaves_it():
    lua, game = load("retail")
    game.shift = True
    double_click(game)
    assert game.count("LFGListSearchPanel_SignUp") == 1
    assert game.count("ApplyToGroup") == 0
    assert sign_up_window(lua).is_open is True


def panel_texts(game):
    """Every piece of text the options panel shows."""
    texts = []
    for i in range(1, len(game.frames) + 1):
        text = game.frames[i].text
        if isinstance(text, str):
            texts.append(text)
    return texts


@check
def a_game_version_with_role_checks_but_no_sign_up_window_still_gets_the_option():
    lua, game = load("mists", {})
    assert game.checkbox("Automatically queue for me") is not None
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 1


@check
def the_options_describe_only_the_role_windows_the_game_version_has():
    lua, game = load("retail")
    note = [t for t in panel_texts(game) if t.startswith("Answers the role window")][0]
    assert "group's leader queues" in note and "sign up for a group yourself" in note and "Hold Shift" in note
    assert "Double-click" not in note, "that has its own checkbox"

    lua, game = load("mists")  # a role check, but no sign-up window
    note = [t for t in panel_texts(game) if t.startswith("Answers the role window")][0]
    assert "group's leader queues" in note
    assert "sign up" not in note and "Shift" not in note


@check
def role_checks_and_invites_are_switched_separately():
    lua, game = load("retail", {"disabled": True})
    invite(game)
    role_check(game)
    assert game.count("AcceptGroup") == 0
    assert game.count("CompleteLFGRoleCheck") == 1
    lua, game = load("retail", {"quiet": True})
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 1
    assert printed(game) == []


@check
def slash_queue_switches_queueing_off_and_on():
    lua, game = load("retail")
    slash = lua.globals().SlashCmdList["AUTOACCEPTINVITE"]
    slash("queue")
    assert lua.globals().AutoAcceptInviteDB.noAutoQueue is True
    assert "queueing for you" in printed(game)[-1] and "OFF" in printed(game)[-1]
    role_check(game)
    game.sign_up()
    assert game.count("CompleteLFGRoleCheck") == 0 and game.count("ApplyToGroup") == 0
    slash("queue")
    assert lua.globals().AutoAcceptInviteDB.noAutoQueue is False
    assert "ON" in printed(game)[-1]
    assert "specialization" in printed(game)[-1], "it says which role it will queue as"
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 1
    assert lua.globals().AutoAcceptInviteDB.disabled is None, "/aai queue must not touch the invite switch"


@check
def game_versions_without_a_group_finder_show_nothing_about_queues():
    lua, game = load("era", {})
    assert game.checkbox("Automatically queue for me") is None
    assert game.checkbox("Not while I'm in a queue") is None
    assert game.checkbox("Auto-accept invites") is not None
    assert game.checkbox("Everyone") is not None
    assert game.checkbox("Print a chat message") is not None
    lua.globals().SlashCmdList["AUTOACCEPTINVITE"]("queue")
    assert "no group finder" in printed(game)[-1]
    role_check(game)  # the event exists there, but the addon does not listen for it
    assert game.count("CompleteLFGRoleCheck") == 0
    invite(game)
    assert game.count("AcceptGroup") == 1


@check
def options_panel_shows_and_changes_the_settings():
    lua, game = load("retail", {"quiet": True})
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    invites = game.checkbox("Auto-accept invites")
    roles = game.checkbox("Automatically queue for me")
    chat = game.checkbox("Print a chat message")
    assert (invites.checked, roles.checked, chat.checked) == (True, True, False)
    game.click(roles)
    game.click(chat)
    game.click(invites)
    db = lua.globals().AutoAcceptInviteDB
    assert (db.disabled, db.noAutoQueue, db.quiet) == (True, True, False)
    role_check(game)
    assert game.count("CompleteLFGRoleCheck") == 0, "unticked means the role check is left alone"
    game.click(roles)
    role_check(game)
    assert "accepted the role check as Damage." in printed(game)[-1]


@check
def options_panel_lets_the_player_pick_one_role_to_queue_as():
    lua, game = load("retail", {})
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    spec, tank, healer, damage = (game.checkbox(label) for label in
                                  ("My current specialization", "Tank", "Healer", "Damage"))
    def ticked():
        return (spec.checked, tank.checked, healer.checked, damage.checked)

    def picked():
        return lua.globals().AutoAcceptInviteCharDB.role

    assert ticked() == (True, False, False, False), "the specialization's role until one is picked"
    game.click(healer)
    assert picked() == "HEALER" and ticked() == (False, False, True, False)
    game.click(healer)  # clicking the ticked one again leaves it ticked
    assert picked() == "HEALER" and ticked() == (False, False, True, False)
    role_check(game)
    assert "accepted the role check as Healer." in printed(game)[-1]
    game.click(spec)
    assert picked() is None and ticked() == (True, False, False, False)


@check
def the_role_to_queue_as_is_kept_per_character():
    lua, game = load("retail", {})
    panel = [f for f in (game.frames[i] for i in range(1, len(game.frames) + 1)) if f.name == "AutoAcceptInvite"][0]
    panel.Show(panel)
    game.click(game.checkbox("Tank"))
    assert lua.globals().AutoAcceptInviteCharDB.role == "TANK"
    assert lua.globals().AutoAcceptInviteDB.role is None, "the account's settings are shared with every other character"

    # Another character of the same account: the shared settings carry over, the role does not.
    lua, game = load("retail", {"quiet": True})
    lua.globals().AutoAcceptInviteDB.role = "TANK"  # even if an account-wide role were left behind
    game.spec_role = "HEALER"
    role_check(game)
    assert args(game, "SetLFGRoles") == (False, False, True, False), "this character goes by its own specialization"

# The in-game self-test (tests/ingame), run here against the stand-in. Players of the form the game
# gives a GUID: "Player-", the realm's number, and a number in hexadecimal.
MEMBER, PAL, BATTLE_NET_PAL = "Player-1-0000000A", "Player-1-0000000B", "Player-1-0000000C"


def load_for_self_test(flavor, saved=None, addon=None, people=True):
    """A fresh game with the addon and its in-game self-test.

    people: the character is in a guild with one other member, and has a friend and a Battle.net
    friend who is playing. Without, it has no guild and no friends at all.
    """
    lua, game = load(flavor, saved, addon, self_test=True)
    if people:
        game.in_guild = True
        game.roster = lua.table_from([game.me, MEMBER])
        game.guild[game.me], game.guild[MEMBER] = True, True
        game.friend_list = lua.table_from([PAL])
        game.friends[PAL] = True
        game.battle_net_list = lua.table_from(
            [lua.table_from({"guid": BATTLE_NET_PAL, "online": True, "program": "WoW", "project": 1})])
        game.battle_net_friends[BATTLE_NET_PAL] = True
    return lua, game


def self_test(lua, game):
    """Type /aaitest in the game. Returns the lines it printed."""
    before = len(printed(game))
    lua.globals().SlashCmdList["AUTOACCEPTINVITETEST"]("")
    return printed(game)[before:]


def failures(lines):
    return [line for line in lines if "FAIL" in line or "failed" in line or "error" in line]


def addon_before_the_fix():
    """The addon as it was before 1.1.2: it took the 7th value of an invite for the inviter's GUID."""
    fixed = "if not IsWelcome(InviterGUID(...)) then return end"
    source = read(ADDON)
    assert fixed in source, "the line this stands on has changed"
    return source.replace(fixed, "if not IsWelcome((select(7, ...))) then return end")


@check
def the_in_game_self_test_passes_on_every_flavor():
    for flavor, place in (("retail", "8th"), ("mists", "7th"), ("era", "7th")):
        lua, game = load_for_self_test(flavor)
        assert printed(game) == [] and game.count("AcceptGroup") == 0, "it does nothing until asked"
        lines = self_test(lua, game)
        text = "\n".join(lines)
        assert failures(lines) == [], "%s:\n%s" % (flavor, text)
        assert "with the inviter's ID %s." % place in text, "%s:\n%s" % (flavor, text)
        for who in ("a stranger:", "a guild member (Member2):", "a friend (Friend1):", "a Battle.net friend (Pal1):",
                    "switched off"):
            assert [line for line in lines if "ok" in line and who in line], "%s, %s:\n%s" % (flavor, who, text)
        assert "all 14 checks passed" in lines[-1], "%s:\n%s" % (flavor, text)


@check
def the_in_game_self_test_catches_an_addon_that_looks_for_the_guid_in_the_wrong_place():
    # The bug 1.1.2 fixed: the 7th value of an invite taken for the GUID, which Retail sends 8th.
    for people in (True, False):  # it shows on a character with no guild and no friends too
        lua, game = load_for_self_test("retail", addon=addon_before_the_fix(), people=people)
        lines = self_test(lua, game)
        assert [line for line in lines if "FAIL" in line and "a stranger" in line
                and "never asked the game who the inviter is" in line], "\n".join(lines)
        assert "checks failed" in lines[-1]
    lua, game = load_for_self_test("era", addon=addon_before_the_fix())  # where the GUID is 7th, that addon was right
    assert failures(self_test(lua, game)) == []


@check
def the_in_game_self_test_needs_no_guild_and_no_friends():
    lua, game = load_for_self_test("retail", people=False)
    lines = self_test(lua, game)
    assert failures(lines) == [], "\n".join(lines)
    assert len([line for line in lines if "skip" in line]) == 3, "\n".join(lines)
    assert [line for line in lines if "ok" in line and "a stranger" in line]
    assert "all 5 checks passed" in lines[-1]


@check
def the_in_game_self_test_leaves_the_settings_and_the_addon_as_they_were():
    lua, game = load_for_self_test("retail", {"from": "GUILD", "quiet": False})
    db = lua.globals().AutoAcceptInviteDB
    lines = self_test(lua, game)
    assert (db["from"], db.disabled, db.evenInQueue, db.quiet) == ("GUILD", None, None, False)
    assert not [line for line in lines if "accepted invite" in line], "the addon itself says nothing meanwhile"
    join(game)
    assert game.count("StaticPopup_Hide") == 0, "the addon is not left waiting to have joined a group"

    invite(game, "Guildie", MEMBER)  # a real invite afterwards is handled as ever, first-time hint included
    assert printed(game)[-1].endswith("accepted invite from Guildie. /aai options to change this.")
    self_test(lua, game)
    join(game)
    assert game.last("StaticPopup_Hide")[1] == "PARTY_INVITE", "a real invite accepted just before is still waited for"


@check
def the_in_game_self_test_puts_the_settings_back_when_the_addon_stops_with_an_error():
    lua, game = load_for_self_test("retail", {"from": "FRIENDS"})
    lua.execute('function IsGuildMember() error("the game changed this function") end')
    lines = self_test(lua, game)
    assert [line for line in lines if "FAIL" in line and "stopped with an error" in line
            and "the game changed this function" in line], "\n".join(lines)
    db = lua.globals().AutoAcceptInviteDB
    assert (db["from"], db.disabled, db.evenInQueue, db.quiet) == ("FRIENDS", None, None, None)


@check
def the_in_game_self_test_says_so_when_it_cannot_run():
    lua, game = load_for_self_test("retail", addon="")  # the addon is not there
    lines = self_test(lua, game)
    assert len(lines) == 1 and "AutoAcceptInvite is not loaded" in lines[0], lines

    lua, game = load_for_self_test("retail")
    game.popup_on_screen = "PARTY_INVITE"  # a real invite, left for the player
    lines = self_test(lua, game)
    assert len(lines) == 1 and "Answer it first" in lines[0], lines
    assert game.count("AcceptGroup") == 0, "a pretend invite that is accepted would accept the real one too"


@check
def the_in_game_self_test_tries_both_known_layouts_when_the_game_documents_none():
    lua, game = load_for_self_test("retail")
    game.no_documentation = True
    lines = self_test(lua, game)
    assert failures(lines) == [], "\n".join(lines)
    assert "could not be read" in lines[1] and "all 27 checks passed" in lines[-1], "\n".join(lines)

    lua, game = load_for_self_test("retail", addon=addon_before_the_fix())
    game.no_documentation = True
    lines = self_test(lua, game)
    eighth = [number for number, line in enumerate(lines) if "8th value" in line][0]
    assert not [line for line in lines[:eighth] if "FAIL" in line], "with the GUID 7th, that addon was right"
    assert [line for line in lines[eighth:] if "FAIL" in line], "with the GUID 8th, it was not"


@check
def the_in_game_self_test_catches_a_game_that_no_longer_knows_a_guild_member():
    lua, game = load_for_self_test("retail")
    game.guild[MEMBER] = False  # say a patch changed the function the addon asks
    lines = self_test(lua, game)
    assert [line for line in lines if "FAIL" in line and "a guild member" in line and "Guild members only" in line
            and "should have been accepted" in line], "\n".join(lines)
    assert "2 of 14 checks failed" in lines[-1]


@check
def the_in_game_self_test_asks_for_the_guilds_member_list_when_it_has_not_arrived():
    lua, game = load_for_self_test("mists", people=False)
    game.in_guild = True
    lines = self_test(lua, game)
    assert game.count("GuildRoster") == 1
    assert [line for line in lines if "skip" in line and "a guild member" in line and "again in a moment" in line]

    game.roster = lua.table_from([game.me])  # it arrived, and this character is the guild's only member
    game.guild[game.me] = True
    lines = self_test(lua, game)
    assert [line for line in lines if "ok" in line and "a guild member (you, the only member listed)" in line]
    assert failures(lines) == [], "\n".join(lines)


@check
def the_self_test_is_installed_for_the_addons_game_versions_and_left_out_of_a_release():
    sys.path.insert(0, ROOT)
    sys.dont_write_bytecode = True  # importing deploy.py must not leave a __pycache__ folder in the repository
    import deploy

    versions = [line for line in read(os.path.join(ROOT, "AutoAcceptInvite.toc")).splitlines()
                if line.startswith("## Interface:")]
    installed = deploy.test_toc().splitlines()
    assert len(versions) == 1 and versions[0] in installed, "the game leaves out an addon that does not list its version"
    assert "AutoAcceptInviteTest.lua" in installed
    assert "  - tests" in read(os.path.join(ROOT, ".pkgmeta")).splitlines(), "the packager must leave the tests folder out"


def main():
    failed = 0
    for function in CHECKS:
        name = function.__name__.replace("_", " ")
        try:
            function()
            print("ok    " + name)
        except Exception as problem:  # a failed check or a Lua error
            failed += 1
            print("FAIL  " + name + "\n      " + (str(problem) or type(problem).__name__).replace("\n", "\n      "))
    print("\n%d of %d checks passed" % (len(CHECKS) - failed, len(CHECKS)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

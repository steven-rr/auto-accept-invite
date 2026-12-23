-- AutoAcceptInviteTest: checks AutoAcceptInvite inside the game, with nobody
-- else needed. It is not part of the released addon: deploy.py copies it into
-- the game next to the addon, and a release leaves the tests folder out.
--
-- /aaitest    hand the addon pretend invites and say what it did with each
--
-- A pretend invite carries the values this game version documents for a real
-- one, in the documented order (what "/api search partyinviterequest" shows),
-- and names a real player: a guild member, a friend and a Battle.net friend,
-- as far as this character has them, and a stranger. Each is tried under the
-- "From" choices of the options. Two things are checked each time: that the
-- addon asked the game about that player's ID and about nothing else, and
-- that it accepted the invite or left it as it should.
--
-- What this cannot show: that the game sends a real invite the way it
-- documents one, and that accepting a real invite puts you in the group. Only
-- a real invite shows those.

local ADDON = "AutoAcceptInvite"
-- The addon's frame that receives the game's events, by the name the addon gives it.
local FRAME = "AutoAcceptInviteFrame"

local PREFIX = "|cff33ff99AutoAcceptInvite test|r: "
local OK, FAIL, SKIP = "  |cff00ff00ok|r  ", "  |cffff0000FAIL|r  ", "  |cff999999skip|r  "

-- Whether a value is text that addons may read. Retail hides some values from
-- addons as "secret" ones, which may not even be compared.
local function IsText(value)
	return not (issecretvalue and issecretvalue(value)) and type(value) == "string"
end

-- "1st", "2nd", "3rd", "8th".
local function Ordinal(n)
	local lastTwo, last = n % 100, n % 10
	if lastTwo >= 11 and lastTwo <= 13 then
		return n .. "th"
	end
	return n .. ((last == 1 and "st") or (last == 2 and "nd") or (last == 3 and "rd") or "th")
end

------------------------------------------------------------------------
-- Watching what the addon does
------------------------------------------------------------------------
-- The addon accepts an invite by calling the game's AcceptGroup, and finds
-- out who the inviter is by asking the game about their GUID. A function of
-- the test runs after each of those calls, which shows both without changing
-- what the calls do. While no real invite is waiting, AcceptGroup does nothing
-- in the game.

local watching = false
local accepted, askedAbout

local function NoteAccepted()
	if watching then
		accepted = true
	end
end

local function NoteAskedAbout(guid)
	if watching then
		askedAbout[#askedAbout + 1] = guid
	end
end

-- Set up at the first /aaitest, not at login: until the test is asked for, it
-- touches nothing.
local isWatchingSetUp = false

local function SetUpWatching()
	if isWatchingSetUp then return end
	isWatchingSetUp = true

	hooksecurefunc("AcceptGroup", NoteAccepted)
	if IsGuildMember then
		hooksecurefunc("IsGuildMember", NoteAskedAbout)
	end
	if C_FriendList and C_FriendList.IsFriend then
		hooksecurefunc(C_FriendList, "IsFriend", NoteAskedAbout)
	end
	if C_BattleNet and C_BattleNet.GetAccountInfoByGUID then
		hooksecurefunc(C_BattleNet, "GetAccountInfoByGUID", NoteAskedAbout)
	end
end

-- Whether this game version can be asked who is a friend or a guild member at
-- all, for a "From" choice. Where it cannot, the addon has nothing to ask.
local function CanAskAbout(from)
	local friends = (C_BattleNet and C_BattleNet.GetAccountInfoByGUID ~= nil)
		or (C_FriendList and C_FriendList.IsFriend ~= nil
			and (not C_FriendList.IsLegacyFriendSystemEnabled or C_FriendList.IsLegacyFriendSystemEnabled()))
	local guild = IsGuildMember ~= nil
	if from == "FRIENDS" then
		return friends and true or false
	elseif from == "GUILD" then
		return guild
	end
	return (friends or guild) and true or false
end

------------------------------------------------------------------------
-- What an invite looks like
------------------------------------------------------------------------
-- The game sends an invite as a row of values: the inviter's name, true/false
-- values, and the inviter's GUID. Where the GUID sits differs between game
-- versions and has moved in a patch. Each game version documents its own row,
-- which is what "/api" shows. The pretend invites follow that, so a game
-- version that moves the GUID again is tried the new way with no change here.
--
-- A layout lists what each value is: "name", "guid", "flag" (true/false),
-- "text" or "number".

-- For a game version whose documentation cannot be read: the two layouts
-- known so far.
local KNOWN_LAYOUTS = {
	{ label = "the inviter's ID as the 7th value, as on the Classic versions",
		"name", "flag", "flag", "flag", "flag", "flag", "guid" },
	{ label = "the inviter's ID as the 8th value, as on Retail",
		"name", "flag", "flag", "flag", "flag", "flag", "flag", "guid", "flag" },
}

-- The game's list of documented events, or nil while it is not loaded.
local function DocumentedEvents()
	local documentation = APIDocumentation
	local events = type(documentation) == "table" and documentation.events
	if type(events) == "table" and #events > 0 then
		return events
	end
end

-- The game loads its documentation only when asked, as "/api" does.
local function LoadDocumentation()
	if not DocumentedEvents() and APIDocumentation_LoadUI then
		pcall(APIDocumentation_LoadUI)
	end
	if not DocumentedEvents() then
		local load = (C_AddOns and C_AddOns.LoadAddOn) or LoadAddOn
		if load then
			pcall(load, "Blizzard_APIDocumentationGenerated")
		end
	end
	return DocumentedEvents()
end

-- The layout of an invite as this game version documents it, or nil when the
-- documentation cannot be read.
local function DocumentedLayout()
	local events = LoadDocumentation()
	if not events then return end

	for _, event in ipairs(events) do
		if event.LiteralName == "PARTY_INVITE_REQUEST" and type(event.Payload) == "table" then
			local layout, hasName = {}, false
			for i, value in ipairs(event.Payload) do
				local kind = value.Type
				if kind == "WOWGUID" then
					layout[i] = "guid"
				elseif kind == "bool" then
					layout[i] = "flag"
				elseif kind == "cstring" or kind == "string" then
					-- The first text is the inviter's name.
					layout[i] = hasName and "text" or "name"
					hasName = true
				else
					layout[i] = "number"
				end
			end
			return layout
		end
	end
end

local function PlaceOf(layout, kind)
	for i, value in ipairs(layout) do
		if value == kind then
			return i
		end
	end
end

------------------------------------------------------------------------
-- Who the pretend invites are from
------------------------------------------------------------------------
-- Real players of each kind the options tell apart, taken from the lists that
-- make them that kind: the guild's member list, the friends list, the
-- Battle.net friends who are playing. A character with no guild and no
-- friends still has the stranger, which is enough to see whether the addon
-- finds the inviter's ID in an invite.
--
-- Each of these returns a player as { guid =, name = }, or nil and why not.

-- The GUID of a player among the values given. The guild's member list gives
-- a member's GUID among many other values, and it is found by its form:
-- "Player-", the realm's number, and a number in hexadecimal.
local function PlayerGUIDAmong(...)
	for i = 1, select("#", ...) do
		local value = select(i, ...)
		if IsText(value) and value:find("^Player%-%d+%-%x+$") then
			return value
		end
	end
end

local function GuildMember(me)
	if not (IsInGuild and IsInGuild()) then
		return nil, "this character is in no guild"
	end

	local count = GetNumGuildMembers and GetNumGuildMembers() or 0
	if count == 0 then
		-- The game fetches the member list when asked, and it arrives a moment later.
		if C_GuildInfo and C_GuildInfo.GuildRoster then
			C_GuildInfo.GuildRoster()
		elseif GuildRoster then
			GuildRoster()
		end
		return nil, "the guild's member list has not arrived yet. Type /aaitest again in a moment"
	end

	-- Another member where there is one: that is who an invite would come from.
	local isListed = false
	for i = 1, count do
		local guid = PlayerGUIDAmong(GetGuildRosterInfo(i))
		if guid == me then
			isListed = true
		elseif guid then
			return { guid = guid, name = (GetGuildRosterInfo(i)) }
		end
	end
	if isListed then
		return { guid = me, name = "you, the only member listed" }
	end
	return nil, "the guild's member list gives no player IDs on this game version"
end

local function CharacterFriend()
	local list = C_FriendList
	if not (list and list.GetNumFriends and list.GetFriendInfoByIndex) then
		return nil, "this game version has no friends list to read"
	end
	if list.IsLegacyFriendSystemEnabled and not list.IsLegacyFriendSystemEnabled() then
		return nil, "this game version has character friends switched off"
	end

	for i = 1, list.GetNumFriends() or 0 do
		local info = list.GetFriendInfoByIndex(i)
		if info and IsText(info.guid) then
			return { guid = info.guid, name = info.name }
		end
	end
	return nil, "nobody is on this character's friends list"
end

-- A Battle.net friend who is playing this game version right now: only then
-- does the game know which character an invite from them would come from.
local function BattleNetFriend()
	if not (BNGetNumFriends and C_BattleNet and C_BattleNet.GetFriendAccountInfo) then
		return nil, "this game version has no Battle.net friends to read"
	end

	for i = 1, BNGetNumFriends() or 0 do
		local account = C_BattleNet.GetFriendAccountInfo(i)
		local game = account and account.gameAccountInfo
		if game and game.isOnline and game.clientProgram == (BNET_CLIENT_WOW or "WoW")
			and game.wowProjectID == WOW_PROJECT_ID and IsText(game.playerGuid) then
			return { guid = game.playerGuid, name = game.characterName }
		end
	end
	return nil, "no Battle.net friend is playing this game version right now"
end

-- A player who is nobody to this character: a GUID of the game's form, on this
-- character's realm, that belongs to no one on its lists.
local function Stranger(me)
	return { guid = "Player-" .. (me:match("^Player%-(%d+)%-") or "1") .. "-0A417E57" }
end

-- "a guild member (Thrall)", or without the name when it may not be read.
local function Described(what, person)
	return IsText(person.name) and (what .. " (" .. person.name .. ")") or what
end

------------------------------------------------------------------------
-- The checks
------------------------------------------------------------------------

-- The "From" choices of the options: what the addon saves for each, and its
-- label there.
local CHOICES = {
	{ key = "EVERYONE", label = "Everyone" },
	{ key = "FRIENDS_GUILD", from = "FRIENDS_GUILD", label = "Friends and guild members" },
	{ key = "FRIENDS", from = "FRIENDS", label = "Friends only" },
	{ key = "GUILD", from = "GUILD", label = "Guild members only" },
}

-- Whether an invite from each kind of player is to be accepted under each
-- choice. A choice is left out where the list the player was taken from does
-- not say: a guild member may be a friend as well, and the other way round.
local KINDS = {
	{ what = "a stranger", find = Stranger,
		expected = { EVERYONE = true, FRIENDS_GUILD = false, FRIENDS = false, GUILD = false },
		passed = "accepted from Everyone only, left for you under the three other choices" },
	{ what = "a guild member", find = GuildMember,
		expected = { EVERYONE = true, FRIENDS_GUILD = true, GUILD = true },
		passed = "accepted from Everyone, Friends and guild members, Guild members only" },
	{ what = "a friend", find = CharacterFriend,
		expected = { EVERYONE = true, FRIENDS_GUILD = true, FRIENDS = true },
		passed = "accepted from Everyone, Friends and guild members, Friends only" },
	{ what = "a Battle.net friend", find = BattleNetFriend,
		expected = { EVERYONE = true, FRIENDS_GUILD = true, FRIENDS = true },
		passed = "accepted from Everyone, Friends and guild members, Friends only" },
}

-- Hands the addon one pretend invite from a player, laid out as given. Returns
-- false and the error when the addon stops with one.
local function SendInvite(frame, layout, person)
	local values = {}
	for i, kind in ipairs(layout) do
		if kind == "name" then
			values[i] = IsText(person.name) and person.name or "Someone"
		elseif kind == "guid" then
			values[i] = person.guid
		elseif kind == "text" then
			values[i] = "text"
		elseif kind == "number" then
			values[i] = 0
		else
			values[i] = false
		end
	end

	accepted, askedAbout = false, {}
	watching = true
	local ok, problem = pcall(frame:GetScript("OnEvent"), frame, "PARTY_INVITE_REQUEST", unpack(values, 1, #layout))
	watching = false
	return ok, problem
end

-- What is wrong with what the addon did with the last pretend invite, as a
-- sentence, or nil when it did as it should. from: the "From" choice in force.
-- expected: whether the invite was to be accepted.
local function WhatWentWrong(ok, problem, person, from, expected)
	if not ok then
		return "the addon stopped with an error: " .. tostring(problem)
	end

	for _, guid in ipairs(askedAbout) do
		if not IsText(guid) or guid ~= person.guid then
			return "the addon asked the game about \"" .. tostring(guid) .. "\", which is not the inviter's ID"
		end
	end
	if from and #askedAbout == 0 and CanAskAbout(from) then
		return "the addon never asked the game who the inviter is, so it did not find their ID in the invite"
	end

	if accepted and not expected then
		return "the invite was accepted, and should have been left for you"
	elseif expected and not accepted then
		return "the invite was left for you, and should have been accepted"
	end
end

-- Runs every check and prints a line for each. Returns how many checks were
-- made and how many of them failed.
local function RunChecks(frame, me)
	local db = AutoAcceptInviteDB
	local checks, failed = 0, 0

	-- The players to invite as. Looking one up must not stop the test: a list
	-- this game version does not let addons read counts as nobody of that kind.
	local people = {}
	for i, kind in ipairs(KINDS) do
		local ok, person, why = pcall(kind.find, me)
		if not ok then
			person, why = nil, "the game's list could not be read: " .. tostring(person)
		end
		people[i] = { person = person, why = why }
	end

	local layouts
	local documented = DocumentedLayout()
	if documented and PlaceOf(documented, "guid") then
		print("This game version documents an invite as " .. #documented .. " values, with the inviter's ID "
			.. Ordinal(PlaceOf(documented, "guid")) .. ".")
		layouts = { documented }
	elseif documented then
		print(FAIL .. "this game version documents an invite with no inviter's ID in it. Friends and guild"
			.. " members cannot be told from strangers without one.")
		return 1, 1
	else
		print("This game version's own description of an invite could not be read, so both layouts known so far are tried.")
		layouts = KNOWN_LAYOUTS
	end

	for _, layout in ipairs(layouts) do
		if layout.label then
			print("With " .. layout.label .. ":")
		end

		for i, kind in ipairs(KINDS) do
			local person = people[i].person
			if not person then
				print(SKIP .. kind.what .. ": " .. tostring(people[i].why) .. ".")
			else
				local problems = {}
				for _, choice in ipairs(CHOICES) do
					local expected = kind.expected[choice.key]
					if expected ~= nil then
						db.from = choice.from
						local ok, problem = SendInvite(frame, layout, person)
						local wrong = WhatWentWrong(ok, problem, person, choice.from, expected)
						checks = checks + 1
						if wrong then
							failed = failed + 1
							problems[#problems + 1] = "From " .. choice.label .. ": " .. wrong
						end
					end
				end

				local who = Described(kind.what, person)
				if #problems == 0 then
					print(OK .. who .. ": " .. kind.passed .. ".")
				end
				for _, problem in ipairs(problems) do
					print(FAIL .. who .. ". " .. problem .. ".")
				end
			end
		end
	end

	-- Switched off, the addon leaves every invite alone.
	db.from, db.disabled = nil, true
	local ok, problem = SendInvite(frame, layouts[1], people[1].person)
	db.disabled = false
	local wrong = WhatWentWrong(ok, problem, people[1].person, nil, false)
	checks = checks + 1
	if wrong then
		failed = failed + 1
		print(FAIL .. "switched off with /aai off: " .. wrong .. ".")
	else
		print(OK .. "switched off with /aai off: an invite is left for you.")
	end

	return checks, failed
end

-- Whether a real invite is on screen. A pretend invite that the addon accepts
-- would accept that one too.
local function IsRealInviteWaiting()
	if StaticPopup_Visible and StaticPopup_Visible("PARTY_INVITE") then
		return true
	end
	return LFGInvitePopup ~= nil and LFGInvitePopup.IsShown ~= nil and LFGInvitePopup:IsShown() and true or false
end

local function AddonVersion()
	local read = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
	return read and read(ADDON, "Version") or "unknown"
end

local function Run()
	local frame = _G[FRAME]
	if not (frame and frame.GetScript and frame:GetScript("OnEvent")) then
		print(PREFIX .. "AutoAcceptInvite is not loaded, or is an older copy that this test cannot reach."
			.. " Check the AddOns list, or copy the current one in with deploy.py.")
		return
	end
	if IsRealInviteWaiting() then
		print(PREFIX .. "an invite is waiting on your screen. Answer it first: a pretend invite that the addon"
			.. " accepts would accept the real one too.")
		return
	end
	local me = UnitGUID("player")
	if not IsText(me) then
		print(PREFIX .. "the game does not give this character's own ID right now. Try again out of combat.")
		return
	end

	local version, _, _, interface = GetBuildInfo()
	print(PREFIX .. "game " .. tostring(version) .. " (" .. tostring(interface) .. "), addon " .. AddonVersion() .. ".")

	-- The checks go through every "From" choice, so the player's own settings
	-- are set aside and put back, whatever happens in between. Meanwhile the
	-- addon is on, does not stop for a queue the player is in, and prints
	-- nothing itself.
	AutoAcceptInviteDB = AutoAcceptInviteDB or {}
	local db = AutoAcceptInviteDB
	local disabled, from, evenInQueue, quiet = db.disabled, db.from, db.evenInQueue, db.quiet
	-- After accepting, the addon waits to have joined the group. No group is
	-- joined here, so that wait is ended, unless it was on for a real invite.
	local wasWaitingToJoin = frame:IsEventRegistered("GROUP_ROSTER_UPDATE")

	db.disabled, db.evenInQueue, db.quiet = false, true, true
	SetUpWatching()
	local ok, checks, failed = pcall(RunChecks, frame, me)
	watching = false

	db.disabled, db.from, db.evenInQueue, db.quiet = disabled, from, evenInQueue, quiet
	if not wasWaitingToJoin then
		frame:UnregisterEvent("GROUP_ROSTER_UPDATE")
	end

	if not ok then
		print(PREFIX .. "|cffff0000the test itself stopped with an error|r: " .. tostring(checks))
	elseif failed > 0 then
		print(PREFIX .. "|cffff0000" .. failed .. " of " .. checks .. " checks failed.|r")
	else
		print(PREFIX .. "|cff00ff00all " .. checks .. " checks passed.|r These were pretend invites, laid out as this"
			.. " game version documents a real one.")
	end
end

SLASH_AUTOACCEPTINVITETEST1 = "/aaitest"
SlashCmdList["AUTOACCEPTINVITETEST"] = Run

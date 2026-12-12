# Universal Bot v6 Phase 3

Status: In development after Phases 1-2. Community code must be built and tested in Python and JavaScript before upload.

## Starboard
- Admin sets starboard channel and reaction threshold
- Messages reaching the threshold are reposted once with author, content, attachment and jump link
- Duplicate starboard posts are prevented in SQLite
- Deleted or moderated messages can be removed from the starboard by staff

## Birthdays
- Members set, view and remove their own birthday
- Admin sets announcement channel and optional birthday role
- Announcements use the member's chosen date only, never a guessed age
- Members can opt out at any time and their stored date is deleted

## Temporary Voice Channels
- Join-to-create channel creates a temporary voice channel for the member
- Owner can rename, limit, lock, unlock and transfer ownership
- Empty temporary channels are deleted automatically
- Bot never deletes permanent channels it did not create

## Invite Tracker
- Track which invite a new member used where Discord provides that data
- Invite counts, inviter leaderboard and leave tracking
- Fake or rejoined invites are marked honestly, not silently inflated
- Requires the right Discord permissions and intents, documented in setup

## Test gate
- Python and JavaScript tests pass for threshold, birthday, temp-voice cleanup and invite counting logic
- Existing v5, Phase 1 and Phase 2 tests still pass
- Secret scan clean, private test server before main server

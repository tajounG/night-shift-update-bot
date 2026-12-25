# Night Shift update bot

Posts in Discord when the Roblox game is updated. GitHub runs it about every 15 minutes, so no computer has to stay on.

## Set it up once

1. **Make the webhook.** In Discord, open the settings of the `game-updates` channel, then Integrations > Webhooks > New Webhook, and copy its URL. Treat this URL like a password: anyone who has it can post in that channel.
2. **Make the repository.** On GitHub, create a new **public** repository and upload everything in this folder, including the hidden `.github` folder. If `.github` won't upload, choose Add file > Create new file, name it `.github/workflows/check-game.yml`, and paste in that file's text.
3. **Save the webhook as a secret.** In the repository, open Settings > Secrets and variables > Actions > New repository secret. Name it `DISCORD_WEBHOOK_URL` and paste the URL as the value. Never put the URL in a file.
4. **Set the game.** In `config.json`, replace `null` after `place_id` with the number that follows `/games/` in the game's Roblox address.
5. **Test it.** Open Actions > Check game > Run workflow, tick the test box and run it. A test message should appear in Discord.
6. **Start watching.** Run it again without the test box. This run remembers the current version and posts nothing. The next update gets posted.

## Each time you update the game

1. Write what changed in `update-notes.txt` and save it.
2. Publish the game in Roblox Studio.

The post appears about 10 to 30 minutes later, or later when GitHub is busy. If the notes are empty or were already posted, the bot sends the `default_text` message.

## Announce a TikTok

Set it up once: make a second webhook in the `announcements` channel, and save its URL as a repository secret named `ANNOUNCE_WEBHOOK_URL`.

Then, after each TikTok you post:

1. In TikTok, tap Share > Copy link.
2. On GitHub, open Actions > Announce TikTok > Run workflow, paste the link and run it.

This works even before `place_id` is set.

## Settings in config.json

| Setting | What it does |
| --- | --- |
| `place_id` | The game's number on Roblox |
| `ping_role_id` | The ID of a role to ping, in quotes, or `null` for no ping |
| `tiktok_profile` | Your TikTok page, shown under each TikTok post, or `null` |
| `bot_name` | The name shown in Discord |
| `bot_avatar_url` | A picture link, or `null` to use the webhook's own picture |
| `color` | The color of the stripe on the post |
| `default_text` | The message used when there are no new notes |
| `settle_minutes` | How long the game must stay unchanged before a post, so that several quick publishes make one post |

To get a role's ID, turn on Developer Mode in Discord's Advanced settings, then right-click or hold the role and choose Copy Role ID.

## Good to know

- Roblox gives only a "last updated" time. Changing the game's settings may move it too, which would cause a post without a real update.
- GitHub can switch off scheduled runs in a public repository that has had no activity for a long time. If posts stop, open Actions and enable the workflow again.

## Run the tests

    python3 -m unittest -v

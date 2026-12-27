# Privacy policy

Last updated: 27 December 2026

Reel Publisher is a small open-source program. You run it on your own computer to post your own videos to your own Instagram account, YouTube channel and Facebook Page.

**In short:** the developer collects nothing. The program has no server, no user accounts, no analytics and no ads. It talks only to the services you connect.

## Who this is about

This policy covers the program in this repository and the Meta and Google apps that its developer uses with it. If you run your own copy, you create your own Meta and Google apps, and the developer cannot see your data.

People who watch or comment on your posts are not affected: the program does not read viewers, followers, comments or messages.

## What the program stores

Everything is stored on the computer that runs it:

- Access tokens and sign-ins for the accounts you connect
- Account IDs, where you enter them
- Your videos, cover images, titles, captions and tags
- The posting queue: status, times, links and IDs of posts, and a log
- In your browser: which platform and posting option you used last

## What it reads from your accounts

- **Instagram:** your account ID and username, and your own posts' captions, links and dates
- **Facebook:** the names, IDs and access tokens of Pages you allow, your token's permissions and expiry date, and your Reels' descriptions, links, dates and processing status
- **YouTube:** your channel's name and ID, and your own videos' titles, details and status

It uses this only to show which account is connected, to post your videos, and to avoid posting the same video twice.

## What it sends, and to whom

When you post, the video, its text, its cover and the time you chose go to the service you picked. Your sign-ins are sent only to the service they belong to.

- **Meta** (Instagram and Facebook): [Meta privacy policy](https://www.facebook.com/privacy/policy/)
- **Google** (YouTube, through YouTube API Services): [Google privacy policy](https://policies.google.com/privacy)
- **GitHub**, only if you set up cover images: the image goes to a public repository that you choose. [GitHub privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement)

These services handle your data under their own policies. Nothing is sold, used for advertising, or shared with anyone else.

## How to delete your data

- **On your computer:** delete `instagram_settings.json`, `youtube_token.json`, the `client_secret` file and `data/queue.db`, or the whole program folder. Clear the panel's site data in your browser.
- **Access to your accounts:** remove the app in your [Facebook settings](https://www.facebook.com/settings?tab=business_tools) or your [Google account](https://myaccount.google.com/connections).
- **Published posts and covers:** delete them on Instagram, Facebook, YouTube or GitHub. Removing the program does not remove them.

The developer holds no data about you, so there is nothing to delete on the developer's side.

## Security

The panel can be opened only from the computer it runs on. Tokens are saved as ordinary files, not encrypted, so keep that computer and those files private.

## Changes and contact

Changes are published on this page, and its history shows every version. For questions, [open an issue](https://github.com/kishor10d/reel-publisher/issues). Issues are public, so never put tokens or private details in them.

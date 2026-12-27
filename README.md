# Reel Publisher

Post videos from a folder to Instagram as Reels, to YouTube as Shorts and to a Facebook Page as Reels. Drop an `.mp4` and a `.txt` into `ready/`, open the panel, press **Post**.

![The Reel Publisher panel: the next Reel with its cover and caption, and the queue below](docs/panel-light.jpg)

- Runs on your own computer; your sign-ins stay there and are only sent to Meta and Google
- Needs only Python 3.8 or newer: nothing else to install
- Keeps a queue in SQLite, so the panel and the command line never post the same video twice
- Edit captions, reorder, hold or skip videos before posting
- Each video has its own Instagram, YouTube and Facebook status; use one, two or all three
- Schedule several videos at once on YouTube or Facebook: they go public on time, even when your computer is off

| Posted Reels | Dark mode |
|---|---|
| ![Posted Reels shown as a grid of covers](docs/posted-grid.jpg) | ![The panel in dark mode](docs/panel-dark.jpg) |

## Quick start

1. Clone or download this project.
2. Copy `instagram_settings.example.json` to `instagram_settings.json` and put your token and account ID in it ([step-by-step guide](#set-up-instagram-access)).
3. Put your files in `ready/`. The names must match:
   ```
   ready/my-video.mp4
   ready/my-video.txt
   ```
4. Start the panel: double-click `start.bat` (Windows) or run `./start.sh` (macOS, Linux). It opens http://localhost:8000.
5. Check that your account name shows at the top, then press **Post to Instagram**.

For YouTube, follow [Set up YouTube access](#set-up-youtube-access) and choose **YouTube** at the top of the panel. You can use YouTube without Instagram. For a Facebook Page, follow [Set up Facebook posting](#set-up-facebook-posting).

New files appear in the panel by themselves within a few seconds. Nothing is posted until you press the button.

## The .txt file

The simplest version is just your caption, posted exactly as written ([example](examples/simple.txt)).

You can also use sections ([example](examples/sections.txt)), handy if you share one file with YouTube:

```
TITLE: Why does your tongue stick to frozen metal? - Science Facts
DESCRIPTION:
Metal pulls heat away so fast that the water on your tongue freezes.
#science #facts
TAGS: science, facts
```

The caption is then the title (up to the first ` - `) followed by the description. `#shorts` is removed and `#reels` is added.
Instagram ignores `TAGS`, `CATEGORY`, `AUDIENCE`, `LANGUAGE` and `SOURCES`. YouTube uses the full title and description, plus:

| Section | Example | If missing |
|---|---|---|
| `TAGS` | `science, facts` | no tags |
| `CATEGORY` | `Science & Technology` | People & Blogs |
| `LANGUAGE` | `Hindi` or `hi` | not set |
| `AUDIENCE` | `Made for kids` | not made for kids |

Instagram allows 2,200 characters; longer captions are cut.

The `.txt` is read once, when the video joins the queue. After that, edit the caption or the YouTube details in the panel.

Optional: `my-video.jpg` (or `my-video_thumb_vertical.jpg`) is shown as the preview in the panel. It becomes the YouTube and Facebook cover, and the Reel's cover if you set up [cover images](#cover-images-optional).

## Set up Instagram access

You do this once. It gives you the two values the project needs: an **access token** and your **Instagram account ID**. Meta renames its menus now and then, so a label may differ slightly from what you see here.

### 1. Prepare your accounts

1. In the Instagram app, switch to a **professional account** (Business or Creator). It is free.
2. Connect that Instagram account to a **Facebook Page** you manage. Create a Page first if you don't have one. Instagram's help pages: [professional accounts](https://help.instagram.com/502981923235522), [connecting a Page](https://help.instagram.com/570895513091465).
3. Your own Facebook account needs **Full control** of the Page, or at least access to **Content**.

### 2. Create the app

1. Open [developers.facebook.com/apps/creation](https://developers.facebook.com/apps/creation/) and log in with that Facebook account. Register as a developer if you are asked to.
2. **App details:** enter any name, such as `My Reel Publisher`, and your email.
3. **Use cases:** pick the one for managing content on Instagram.
4. **Business:** choose **I don't want to connect a business portfolio yet**.
5. Go through **Requirements** and **Overview**, then press **Go to dashboard**.
6. If the dashboard offers two kinds of Instagram setup, use **API setup with Facebook login**.

Leave the app in **Development** mode. You are its admin and only post to your own account, so it needs no App Review.

### 3. Get a first token

1. Open the [Graph API Explorer](https://developers.facebook.com/tools/explorer/).
2. Under **Meta App**, choose your new app.
3. Under **Permissions**, add these four:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_show_list`
   - `pages_read_engagement`

   If you got your role on the Page through a business portfolio, add `ads_management` and `ads_read` too.
4. Press the button that generates an access token. Log in, and select your Page **and** your Instagram account when asked.

This token works for only about an hour, so carry on with the next step.

### 4. Make it long-lived

In your app's dashboard, open **App settings > Basic** and copy the **App ID** and **App secret**. Put them and the token from step 3 into this address, and open it in your browser:

```
https://graph.facebook.com/v23.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=TOKEN_FROM_STEP_3
```

Copy the `access_token` from the answer. It lasts about 60 days. Then remove the address from your browser history, because it contains your app secret.

### 5. Get the Page token and your Instagram account ID

1. Back in the Graph API Explorer, paste the long-lived token into the **Access Token** field.
2. Run this request:
   ```
   me/accounts?fields=name,access_token,instagram_business_account{id,username}
   ```
3. Find your Page in the answer and copy two values:

```
{
  "name": "My Page",
  "access_token": "EAAB...",               <- access_token for the settings
  "instagram_business_account": {
    "id": "17841400000000000",             <- ig_user_id for the settings
    "username": "my_account"
  }
}
```

This Page token has **no expiry date** when it comes from a long-lived token. It can still stop working, for example if you change your Facebook password or remove the app. If that happens, repeat steps 3 to 5.

### 6. Add them to the settings

Copy `instagram_settings.example.json` to `instagram_settings.json` and fill in the first two values. Leave the `facebook` and `github_covers` parts empty unless you set them up later:

```json
{
  "access_token": "EAAB...",
  "ig_user_id": "17841400000000000"
}
```

Start the panel and press the account button at the top, or run `python post.py --check`. You should see your Instagram username.

Keep `instagram_settings.json` and your app secret private: anyone with the token can post to your account. Git ignores the settings file.

### If the setup does not work

| Problem | What to check |
|---|---|
| `me/accounts` returns an empty list | The Page was not selected in step 3, or `pages_show_list` is missing. Generate the token again. |
| No `instagram_business_account` in the answer | The Instagram account is not professional, or not connected to that Page (step 1) |
| "Error validating access token" | The token expired or was cut off when copied. Repeat steps 3 to 5. |
| Your account name shows but posting is refused | `instagram_content_publish` is missing, or Meta wants you to complete Page Publishing Authorization for the Page |
| This needs "ig_user_id" | Add the account ID from step 5 |

### Instagram Login tokens

Meta also offers tokens that start with `IG` and need no Facebook Page. The project accepts them, but Meta's [publishing guide](https://developers.facebook.com/docs/instagram-platform/content-publishing) documents uploading a file from your computer for Facebook Login only, so posting may be refused. To try one, open **Instagram > API setup with Instagram business login** in your app's dashboard, press **Generate token**, and leave `ig_user_id` empty. It lasts 60 days and is renewed after each post.

## Set up YouTube access

You do this once, and it is free. Google renames its menus now and then, so a label may differ slightly.

1. Open the [Google Cloud console](https://console.cloud.google.com/projectcreate) and create a project, for example `Reel Publisher`.
2. Open the [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) page, check that your project is selected at the top, and press **Enable**.
3. Open [Google Auth Platform](https://console.cloud.google.com/auth/overview) and press **Get started**. Enter an app name and your email, and choose **External** as the audience.
4. Open **Audience** and press **Publish app**, so that the status is **In production**. If it stays on **Testing**, your sign-in stops working every 7 days.
5. Open **Clients**, press **Create client**, choose **Desktop app** and create it. Download the JSON file.
6. Put that file into this project's folder, next to `server.py`. Its name starts with `client_secret`; leave it like that.
7. Start the panel, choose **YouTube**, and press **Sign in to YouTube**. Pick the account of your channel. Google may warn that it has not verified the app: it is your own app, so open **Advanced** and continue. Tick every permission.

The panel then looks at your channel and marks videos that are already there, by title. The first time, upload one video as **Private** and look at it in YouTube Studio.

Keep `client_secret...json` and `youtube_token.json` private. Git ignores both. To disconnect, delete `youtube_token.json` and remove the app from your [Google account](https://myaccount.google.com/connections).

### Good to know

- **Scheduling:** a scheduled video is uploaded straight away as private, and YouTube makes it public at the time you chose. To change the time later, use YouTube Studio.
- **Publishing times:** the panel suggests the next free time out of 08:00, 12:30, 17:30 and 20:00 on your computer's clock. To use others, set `YOUTUBE_TIMES` in [`.env`](#settings).
- **Shorts:** YouTube itself decides that a video is a Short, from its shape and length.
- **Limits:** Google allows 100 API uploads a day by default. YouTube may also limit your channel.
- **No doubles:** the panel refuses a video when your channel already has one with the same title.
- **Covers:** if YouTube does not accept the cover, the video stays up and the panel tells you why. YouTube may ask you to verify your phone number first.

## Set up Facebook posting

Instagram's API has no switch that shares a Reel to Facebook, so the panel posts the video to your Page itself. This works for **Pages**, not for personal profiles. It needs the Meta app from [Set up Instagram access](#set-up-instagram-access) and a token with more permissions. Keep it separate, so that your Instagram token stays as it is.

1. In your app's dashboard, open **Use cases** and add the one for managing everything on your Page, if it is not there yet.
2. In the [Graph API Explorer](https://developers.facebook.com/tools/explorer/), choose your app and add these permissions:
   - `pages_show_list`, `pages_read_engagement` and `pages_manage_posts`: needed to post
   - `pages_read_user_content` and `pages_manage_engagement`: needed for covers
3. Generate the token and select your Page when asked. Then [make it long-lived](#4-make-it-long-lived).
4. Paste the long-lived token into the Explorer and run `me/accounts?fields=name,access_token`. Copy the `access_token` of your Page.

   If the answer is an empty list, which happens with Pages in a business portfolio, run `PAGE_ID?fields=name,access_token` instead. The Page ID is under **About > Page transparency** on your Page.
5. Put it in the `facebook` part of `instagram_settings.json`. If that part is missing, add it, and mind the comma on the line before it:
   ```json
   "facebook": {
     "access_token": "PAGE_TOKEN"
   }
   ```
6. Restart the panel, choose **Facebook** and press the account button at the top. You should see the name of your Page. If the panel says that the token stops working on some date, step 3 or 4 was skipped. Then press **Sync Facebook** to mark Reels that are already there.

**Check that others can see your Reels.** Meta shows content made by an app in **Development** mode only to people with a role in that app. Post one Reel, then open it in a private browser window. If it is not visible there, switch the app to **Live** in its dashboard; Meta asks for a privacy policy address first. You can adapt [this one](PRIVACY.md) for your own app.

### Good to know

- **Scheduling:** from 20 minutes to 29 days ahead. The panel suggests the times in `FACEBOOK_TIMES` in [`.env`](#settings). To change or cancel a scheduled Reel, use Meta Business Suite.
- **Videos:** vertical 9:16, 3 to 90 seconds. Facebook allows 30 Reels a day through the API.
- **Caption:** starts as a copy of the Instagram caption, and you can edit each one separately. With a sectioned `.txt`, short tags from its `TAGS` line are added until there are 5 related hashtags, and `#reels` comes last. `#short`, `#shorts` and similar are always removed.
- **No doubles:** the panel refuses a video when your Page already has a Reel with the same caption, whatever its hashtags. It cannot see Reels that are scheduled elsewhere.

## Cover images (optional)

This section is about Instagram; YouTube and Facebook covers need no setup. By default the Reel's cover is a frame of the video. To use your own image, Instagram needs a public link to it, so the panel can upload it to a GitHub repository first. Skip this section and everything works without it.

1. Create a **public** GitHub repository just for covers, for example `reel-covers`, with a README so that it is not empty.
2. Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new): under **Repository access** choose **Only select repositories** and pick that one, then set the **Contents** permission to **Read and write**.
3. Fill in the `github_covers` part of `instagram_settings.json`, or add it if it is missing:
   ```json
   "github_covers": {
     "repo": "your-name/reel-covers",
     "token": "github_pat_..."
   }
   ```
4. Press the account button at the top of the panel; it also checks the repository.

Put a JPEG next to the video: `my-video_thumb_vertical.jpg` or `my-video.jpg`, vertical 9:16 (1080 x 1920 works well), up to 8 MB. If there is no image, or anything goes wrong with it, the Reel is posted with a video frame as before and the log says why.

Uploaded covers are public and stay in the repository. You can delete them once the Reel is live, but they remain in its Git history. Uploads are recorded under GitHub's no-reply address for the repository owner, never your real email.

## Settings

Copy [`.env.example`](.env.example) to `.env` and change what you need. Every line is optional.

| Key | Meaning | Default |
|---|---|---|
| `READY_DIR` | Folder with your videos, for example `D:/videos/ready` | `ready` |
| `PANEL_PORT` | Port of the panel; needs a restart | `8000` |
| `YOUTUBE_TIMES`, `FACEBOOK_TIMES` | Publishing times to suggest | `08:00,12:30,17:30,20:00` |
| `YOUTUBE_CATEGORY` | For new videos without a `CATEGORY` line | `People & Blogs` |
| `FACEBOOK_HASHTAGS` | Related hashtags wanted in a new Facebook caption | `5` |
| `LAST_HASHTAG` | Ends new Instagram and Facebook captions | `#reels` |
| `COVER_MOMENT_MS` | Moment of the video that becomes the Instagram cover | `1500` |
| `META_API_VERSION` | Version of Meta's API | `v23.0` |

Sign-ins stay out of `.env`. `instagram_settings.json` holds the ones for Meta and GitHub:

| Key | Meaning |
|---|---|
| `access_token` | Your token (required) |
| `ig_user_id` | Your Instagram account ID (required, except for tokens that start with `IG`) |
| `github_covers` | Optional, see [cover images](#cover-images-optional) |
| `facebook` | Optional, see [Facebook posting](#set-up-facebook-posting). Can also hold `page_id`, if the token can use several Pages |

The older keys `ready_dir`, `thumb_offset_ms` and `api_version`, and `slots` in `youtube_settings.json`, still work; `.env` wins.

## Command line

The command line posts to Instagram only.

```
python post.py              show the next video, ask, then post it
python post.py --yes        post the next video without asking
python post.py --file NAME  post one video
python post.py --dry-run    show what would be posted
python post.py --list       list every video and its status
python post.py --check      test the token
```

## If something goes wrong

- **"Request processing failed"**: Instagram sometimes refuses an upload and accepts it a minute later. Press Post again.
- **"The Reel may still have gone live"**: look at your profile first. If it is there, use **Mark as posted**.
- **Already posted some of these videos?** Press **Sync Instagram** to match recent posts by caption, or choose **Mark this and earlier as posted** from the menu of the last one you posted.
- **"Check YouTube Studio before you try again"**: the upload was cut off at the very end. Press **Sync YouTube**; if the video arrived, it is marked as uploaded.
- **Start over:** stop the panel and delete `data/queue.db`. The panel then forgets what was posted.

**No doubles on Instagram:** the panel refuses a video when one of your last 100 posts has the same caption, whatever its hashtags. If you edited the caption in the Instagram app, it cannot tell.

Instagram limits how many posts an account can publish through the API in 24 hours.

## Licence

[MIT](LICENSE) · [Privacy policy](PRIVACY.md) · [Terms of use](TERMS.md)

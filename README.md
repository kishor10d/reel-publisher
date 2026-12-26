# Reel Publisher

Post videos from a folder to Instagram as Reels. Drop an `.mp4` and a `.txt` into `ready/`, open the panel, press **Post**.

- Runs on your own computer; your Instagram token stays there and is only sent to Meta's servers
- Needs only Python 3.8 or newer: nothing else to install
- Keeps a queue in SQLite, so the panel and the command line never post the same video twice
- Edit captions, reorder, hold or skip videos before posting

## Quick start

1. Clone or download this project.
2. Copy `instagram_settings.example.json` to `instagram_settings.json` and put your token in it ([how to get one](#get-an-access-token)).
3. Put your files in `ready/`. The names must match:
   ```
   ready/my-video.mp4
   ready/my-video.txt
   ```
4. Start the panel: double-click `start.bat` (Windows) or run `./start.sh` (macOS, Linux). It opens http://localhost:8000.
5. Press **Check token**, then **Post to Instagram**.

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
`TAGS`, `CATEGORY`, `AUDIENCE`, `LANGUAGE` and `SOURCES` are ignored. Instagram allows 2,200 characters; longer captions are cut.

The `.txt` is read once, when the video joins the queue. After that, edit the caption in the panel.

Optional: `my-video.jpg` (or `my-video_thumb_vertical.jpg`) is shown as the preview in the panel. It becomes the Reel's cover only if you set up [cover images](#cover-images-optional).

## Get an access token

You need an Instagram **professional** account (Business or Creator) and an app at [developers.facebook.com](https://developers.facebook.com/apps). Two kinds of token work with this project:

| | Facebook Login token | Instagram Login token (starts with `IG`) |
|---|---|---|
| Permissions | `instagram_basic`, `instagram_content_publish`, `pages_read_engagement` | `instagram_business_basic`, `instagram_business_content_publish` |
| `ig_user_id` | Required: your Instagram account ID | Leave empty, it is looked up |
| Needs a linked Facebook Page | Yes | No |
| Renewal | You replace it when it expires | Renewed for 60 days after each post |

**Which one?** This project uploads the file straight from your computer. Meta's [publishing guide](https://developers.facebook.com/docs/instagram-platform/content-publishing) documents that kind of upload for Facebook Login only, so an Instagram Login token may be refused at the upload step.

For an Instagram Login token: in your app's dashboard open **Instagram > API setup with Instagram business login** and press **Generate token** next to your account ([Meta's guide](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/get-started)). It expires after 60 days without a post.

Keep `instagram_settings.json` private: anyone with the token can post to your account. Git ignores it.

## Cover images (optional)

By default the cover is a frame of the video. To use your own image, Instagram needs a public link to it, so the panel can upload it to a GitHub repository first. Skip this section and everything works without it.

1. Create a **public** GitHub repository just for covers, for example `reel-covers`, with a README so that it is not empty.
2. Create a [fine-grained token](https://github.com/settings/personal-access-tokens/new): under **Repository access** choose **Only select repositories** and pick that one, then set the **Contents** permission to **Read and write**.
3. Add this to `instagram_settings.json`:
   ```json
   "github_covers": {
     "repo": "your-name/reel-covers",
     "token": "github_pat_..."
   }
   ```
4. Press **Check token** in the panel; it also checks the repository.

Put a JPEG next to the video: `my-video_thumb_vertical.jpg` or `my-video.jpg`, vertical 9:16 (1080 x 1920 works well), up to 8 MB. If there is no image, or anything goes wrong with it, the Reel is posted with a video frame as before and the log says why.

Uploaded covers are public and stay in the repository. You can delete them once the Reel is live, but they remain in its Git history. Uploads are recorded under GitHub's no-reply address for the repository owner, never your real email.

## Settings

`instagram_settings.json`:

| Key | Meaning |
|---|---|
| `access_token` | Your token (required) |
| `ig_user_id` | Your Instagram account ID |
| `thumb_offset_ms` | Which moment of the video becomes the cover; default `1500` (1.5 seconds) |
| `ready_dir` | Use another folder instead of `ready/`, for example `"D:/videos/ready"` |
| `github_covers` | Optional, see [cover images](#cover-images-optional) |
| `api_version` | Graph API version; default `v23.0` |

To use another port, set the environment variable `PANEL_PORT`.

## Command line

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
- **Already posted some of these videos?** Press **Sync Instagram** to match recent posts by caption, or **Posted up to here** on the last one you posted.
- **Start over:** stop the panel and delete `data/queue.db`. The panel then forgets what was posted.

Instagram limits how many posts an account can publish through the API in 24 hours.

## Licence

[MIT](LICENSE)

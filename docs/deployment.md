# Put the demo online (Streamlit Community Cloud)

**Status: prepared, not deployed.** The start file was tested on a laptop, not on the hosting service. The clicks come from the official pages listed at the end, read on 2026-12-30. Names on the site can change.

## What visitors get

- The normal app with **synthetic data and small demo models**. No PaySim data and no real models.
- **No AI model.** The assistant shows the fixed summary.
- A notice on every page: decisions and imports are reset when the app restarts. Every start makes a new database.
- The app of a public repository can be opened by anyone who has the address. They still need one of your demo passwords.

## Before you start

1. The branch with `src/fraudlens/ui/online_app.py` is merged into `main`, and CI is green.
2. You have admin rights on the GitHub repository. Community Cloud needs them to deploy.
3. Choose five **new** passwords with at least 12 characters. Do not reuse a password from anywhere else, and do not take the ones from your local `demo_users.txt`. A password manager can create them.
4. Do not add a payment method. The pages we read ask for none. If the site asks for one, stop.

## Deploy: the clicks

1. Open [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub. For a public repository the default permissions are enough. Do not grant access to private repositories.
2. Click **Create app** in the upper right corner.
3. "Do you already have an app?" Click **Yup, I have an app**.
4. Fill in:

   | Field | Value |
   |---|---|
   | Repository | `yashbedekar07/fraudlens` |
   | Branch | `main` |
   | Main file path | `src/fraudlens/ui/online_app.py` |
   | App URL (optional) | a free name with 6 to 63 characters, for example `fraudlens-demo` |

5. Click **Advanced settings**.
6. **Python version:** choose **3.11**, the version our CI tests. The preselected version is 3.12, which we have not tested. The page does not list the choices; if 3.11 is not offered, keep 3.12 and read the log.
7. **Secrets:** paste this and put your own passwords between the quotes:

   ```toml
   [passwords]
   investigator1 = ""
   investigator2 = ""
   supervisor = ""
   analyst = ""
   auditor = ""
   ```

8. Click **Save**, then start the deployment with the button on the form. The first start installs all packages and can take several minutes.

Nothing else is needed: `requirements.txt` and `packages.txt` (the system library `libgomp1` for LightGBM) are read from the repository.

**Never put the passwords into a file in the repository.** `.streamlit/secrets.toml` is ignored by git, in case you test locally.

## Check it after the deployment

1. The login page shows the notice "Online demo".
2. Log in as `investigator1`, open the first case, take it and clear it.
3. In the Assistant tab, "Why was this ranked for review?" gives the fixed summary.
4. Click **Manage app** in the lower right corner, open the menu next to it, and click **Reboot app**. The decision from step 2 must be gone.

## Later

| Task | Clicks |
|---|---|
| Change a password | At share.streamlit.io, the menu (three dots) next to the app, **Settings**, **Secrets**, edit, **Save**. Then **Reboot**, so that nobody stays logged in |
| Only invited people | The app's **Settings**, **Sharing**, "Only specific people can view this app", and add their email addresses |
| Update the app | Merge into `main`. The app follows the branch |
| Read the log | **Manage app** in the lower right corner of the app |
| Take it offline | The menu next to the app, **Delete** |

## Limits

- **Memory:** the page names 690 MB as the lowest and 2.7 GB as the highest limit ("as of February 2024", can change). On a laptop the app used 336 MB after it made the demo data and showed the login page. Memory with several visitors was not measured.
- An app without visitors for 12 hours goes to sleep. The next visitor can wake it up and has to wait for a new start.
- Anyone who can open the page can lock a username for 15 minutes with five wrong passwords. For a demonstration in front of an audience, use the local app.
- Visitors with the same demo user share that user's cases. All of them work in one database.
- The analyst can upload files. Only upload invented data: the server is in the United States and is not ours.
- The app is a demonstration, not a protected production system.

## If it does not start

| Message | Reason |
|---|---|
| "FraudLens is not set up yet" | A password is missing in the secrets or is shorter than 12 characters. The message names the user |
| `libgomp.so.1: cannot open shared object file` in the log | `packages.txt` is missing in the branch, or the app needs a reboot |
| The page never loads | Look into the log under **Manage app**. Check that `.streamlit/config.toml` has no `address` |

## Sources (read on 2026-12-30)

- [Deploy your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
- [App dependencies](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies)
- [Secrets management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
- [File organization](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization)
- [Manage your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app) and [app settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings)
- [Share your app](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)
- [Status and limitations](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)

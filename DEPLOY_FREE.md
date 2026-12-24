# Free Production Deployment Guide (Cloudflare R2 + Neon PostgreSQL + Render/Vercel)

Deploy your Play Store-style APK storefront for **$0/month** with permanent database persistence and 10 GB of free file storage + unlimited download bandwidth.

---

## Step 1: Create a Free Cloudflare R2 Bucket (10 GB Free)

> **Note**: Cloudflare asks for a payment method (card or PayPal) during R2 activation to prevent abuse, but charges **$0** while you stay within the 10 GB/month storage free tier (and egress/downloads are always free).

1. Log in to the [Cloudflare Dashboard](https://dash.cloudflare.com/) and open **R2 Object Storage**.
2. Click **Create bucket** (e.g., `appforge-apks`) and select **Automatic** location.
3. **Enable Public Access** (for icons, banners, screenshots, and videos):
   - Open your bucket → **Settings** → **Public Access**.
   - Enable **R2.dev subdomain** (e.g., `https://pub-xxxxxxxxxxxxxxxx.r2.dev`) or connect a custom domain.
   - Copy that URL as your `R2_PUBLIC_URL`.
4. **Configure CORS** (required so your browser can upload large APKs/videos directly to R2):
   - In your bucket → **Settings** → **CORS Policy**, click **Add CORS policy** and paste:
   ```json
   [
     {
       "AllowedOrigins": [
         "http://127.0.0.1:5000",
         "https://YOUR-RENDER-APP.onrender.com"
       ],
       "AllowedMethods": ["GET", "PUT", "HEAD"],
       "AllowedHeaders": ["*"],
       "ExposeHeaders": ["ETag"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```
   *(Update `https://YOUR-RENDER-APP.onrender.com` once Render gives you your live URL.)*
5. **Create R2 API Keys**:
   - Go to **R2 Object Storage** → **Manage R2 API Tokens** → **Create API token**.
   - Give it **Object Read & Write** permission for your bucket.
   - Copy:
     - `R2_ACCOUNT_ID` (shown on the R2 overview page)
     - `R2_ACCESS_KEY_ID`
     - `R2_SECRET_ACCESS_KEY`
     - `R2_BUCKET_NAME`

---

## Step 2: Create a Free Neon PostgreSQL Database

1. Sign up at [Neon](https://neon.tech/) (free tier, no credit card required).
2. Create a new project (e.g., `appforge-store`).
3. On the project dashboard, copy the **Connection String** (`postgresql://user:password@ep-....neon.tech/neondb?sslmode=require`).
4. Save this as your `DATABASE_URL`.
   - You do **not** need to run any SQL manually—the app automatically creates the `apps` and `screenshots` tables on startup.

---

## Step 3: Push Code to GitHub

```bash
cd C:\Users\user\.gemini\antigravity\scratch\play-store-app
git init
git add .
git commit -m "Initial AppForge Play Store deployment"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

*(`.gitignore` already excludes `.env`, `.venv/`, `store.db`, and `uploads/`.)*

---

## Step 4: Deploy for Free on Render (Recommended)

1. Sign in to [Render](https://render.com/) with GitHub.
2. Click **New +** → **Blueprint** (or **Web Service**) and select your GitHub repository.
   - Render automatically detects `render.yaml` (`pip install -r requirements.txt` and `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120`).
3. Add these **Environment Variables** in Render:
   - `SITE_NAME` = your unique store brand name (used in navbar, page titles, and Google search results)
   - `SITE_URL` = your live Render URL (e.g., `https://your-app.onrender.com`)
   - `GOOGLE_SITE_VERIFICATION` = *(add in Step 5 below)*
   - `ADMIN_PASSWORD` = your chosen admin password
   - `SESSION_SECRET` = any long random string (or let Render auto-generate)
   - `DATABASE_URL` = your Neon PostgreSQL connection string
   - `R2_ACCOUNT_ID` = your Cloudflare Account ID
   - `R2_ACCESS_KEY_ID` = your R2 Access Key ID
   - `R2_SECRET_ACCESS_KEY` = your R2 Secret Access Key
   - `R2_BUCKET_NAME` = your R2 bucket name
   - `R2_PUBLIC_URL` = your R2 public URL (e.g., `https://pub-xxxx.r2.dev`)
4. Click **Deploy**. Once live, update your R2 CORS `AllowedOrigins` with your `.onrender.com` URL.

### Alternative: Deploy on Vercel
This repo also includes `vercel.json` for Vercel's Python runtime. Connect your GitHub repo in Vercel, paste the same environment variables above, and deploy.

---

## Step 5: Submit to Google Search Console (Fast Indexing & Brand Ranking)

1. Open [Google Search Console](https://search.google.com/search-console/) and click **Add Property** → **URL prefix** → enter your live site URL (e.g., `https://your-app.onrender.com`).
2. Choose **HTML tag** verification and copy only the `content="..."` token.
3. Paste that token into your `GOOGLE_SITE_VERIFICATION` environment variable on Render/Vercel and redeploy (or wait a few seconds for restart).
4. Return to Google Search Console and click **Verify**.
5. Once verified, open **Sitemaps** in the left sidebar, enter `sitemap.xml`, and click **Submit**.
   - `/sitemap.xml` dynamically lists your homepage and every published app/game page (`/apps/<slug>`).
   - `/robots.txt` automatically allows crawlers to index your storefront and app pages while blocking `/admin` and `/api/`.

---

## Step 6: Verify Production

1. Open your live URL—the 4 sample apps/games will auto-seed into Neon PostgreSQL and Cloudflare R2 on first boot.
2. Click the discreet circular **CR** monogram badge in the bottom-right corner and sign in with `ADMIN_PASSWORD`.
3. Upload a test `.apk` and verify it uploads directly to R2 and downloads with `application/vnd.android.package-archive`.

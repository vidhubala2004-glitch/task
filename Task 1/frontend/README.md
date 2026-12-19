# BDM Beat — Frontend (Netlify)

Static HTML/CSS/JS frontend for **BDM Beat**, ready for **Netlify** deployment (no build step required).

## Connect to Your Vercel Backend
After deploying `backend/` to Vercel, pick **either** option:

- **Option A (Easiest):** Open `config.js` and set `PRODUCTION_API_URL` to your Vercel backend URL:
  ```js
  const PRODUCTION_API_URL = "https://your-backend.vercel.app";
  ```
- **Option B (Netlify Proxy):** Uncomment the `/api/*` redirect block in `netlify.toml` and replace `YOUR-BACKEND.vercel.app` with your Vercel URL.

## Deploy to Netlify
- **GitHub import:** Connect your repo in Netlify and set **Base directory** (or **Publish directory**) to `frontend` with no build command.
- **Drag & drop:** Drag the `frontend` folder directly into Netlify Drop (`https://app.netlify.com/drop`).

## Run Locally
Start the backend on port `8000`, then serve `frontend/` on port `3000`:
```powershell
cd frontend
python -m http.server 3000
```
Open:
- BDM App: `http://localhost:3000`
- Manager View: `http://localhost:3000/manager.html`

## Automated Apify → Supabase Job Scraper

This project runs an Apify actor every 2 minutes and upserts the scraped job data into a Supabase PostgreSQL table called `raw_jobs`.

### 1. Create `raw_jobs` table in Supabase

Run this SQL in the Supabase SQL editor:

```sql
create table public.raw_jobs (
  job_id text primary key,
  job_title text,
  company_name text,
  location_city text,
  experience_required text,
  skills_list text,
  job_description text
);
```

### 2. Create `.env`

In the project root, create a `.env` file:

```env
APIFY_API_TOKEN=your_apify_token_here
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_KEY=your_supabase_service_role_key_here
```

- `APIFY_API_TOKEN`: from your Apify account.
- `SUPABASE_URL`: from Supabase **Project Settings → API → Project URL**.
- `SUPABASE_KEY`: use the **service_role** key from **Project Settings → API** (do not expose it publicly).

### 3. Install dependencies

From the project directory:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 4. Run the scraper

With the virtual environment activated:

```bash
python main.py
```

The script will:

- Run the `devnull/naukri-scraper` Apify actor immediately.
- Map the JSON response to the `raw_jobs` schema and upsert on `job_id`.
- Schedule the same pipeline to run every 2 minutes.

Check the terminal logs and the `raw_jobs` table in Supabase to verify that data is flowing correctly.


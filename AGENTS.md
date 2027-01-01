# AGENTS.md — Intelligent Agentic Meal Planner

> Navigation guide for AI coding agents working on this full-stack application.

---

## Project Overview

This is a **stateful, full-stack AI meal planner** with a decoupled architecture:

| Layer | Tech | Directory |
|-------|------|-----------|
| Backend API | **FastAPI** (Python 3.12) | `backend/` |
| Frontend PWA | **Next.js 15** + React 19 + TypeScript | `frontend/` |
| Database | **Cloud Firestore** | — (remote) |
| AI Models | **Gemini 2.5 Pro & Flash** via `google-genai` SDK | — (API) |
| Auth | **Firebase Authentication** (email/password) | Both layers |
| CI/CD | **GitHub Actions** → Cloud Run (backend), **Firebase App Hosting** (frontend) | `.github/workflows/` |

The app lets users photograph their fridge, extract ingredients with Gemini Vision, generate a 5-day meal plan from a personal recipe library, rate recipes, and produce AI-categorised grocery lists that sync across devices.

---

## Directory Structure

```
Recipes_plannerApp/
├── backend/                  # FastAPI REST API (Python)
│   ├── main.py               # App entrypoint: lifespan, CORS, router mounting
│   ├── config.py             # Pydantic Settings — env vars, Firebase creds parsing
│   ├── models.py             # All Pydantic request/response models
│   ├── middleware/
│   │   └── auth.py           # Firebase ID token verification (get_current_user dependency)
│   ├── routers/
│   │   ├── recipes.py        # GET /api/recipes, GET /api/recipes/{uid}, GET /api/recipes/{uid}/image
│   │   ├── meal_plans.py     # GET|POST /api/meal-plan, POST /api/meal-plan/{id}/replace, POST /api/meal-plan/vision
│   │   ├── grocery.py        # GET|POST /api/grocery-list, PUT /api/grocery-list/checks
│   │   └── users.py          # GET /api/user/profile, PUT /api/user/preferences, PUT /api/user/rating
│   ├── services/
│   │   ├── firestore.py      # All Firestore reads/writes (recipes, meal_plans, grocery_lists, users)
│   │   ├── gemini.py         # Gemini AI calls: plan generation, meal replacement, vision extraction
│   │   └── grocery_ai.py     # Gemini-powered grocery list consolidation & categorisation
│   ├── Dockerfile            # Python 3.12-slim, runs uvicorn on $PORT (default 8080)
│   ├── requirements.txt      # Python dependencies
│   ├── .env.example          # Template for backend secrets
│   └── .env                  # Local secrets (DO NOT COMMIT — gitignored)
│
├── frontend/                 # Next.js 15 PWA (TypeScript)
│   ├── app/
│   │   ├── layout.tsx        # Root layout: Outfit font, AuthProvider, Navbar
│   │   ├── globals.css       # Full design system — custom CSS, glassmorphism, animations
│   │   ├── page.tsx          # Home — Meal Plan view (week carousel + recipe cards)
│   │   ├── login/page.tsx    # Login/signup page (Firebase email/password auth)
│   │   ├── profile/page.tsx  # User preferences & dietary goals editor
│   │   ├── grocery/page.tsx  # Grocery list view with cross-device check syncing
│   │   └── recipes/page.tsx  # Full recipe library browser
│   ├── components/
│   │   ├── AuthProvider.tsx   # React context: auth state, login guard, redirects
│   │   ├── Navbar.tsx         # Bottom navigation bar (Meals, Grocery, Recipes, Profile)
│   │   ├── WeekCarousel.tsx   # Infinite week selector (← Week | Mon DD – Fri DD | Week →)
│   │   ├── RecipeCard.tsx     # Meal plan day card: image, name, reasoning, rating, replace
│   │   ├── RecipeSheet.tsx    # Bottom sheet overlay: full recipe details (directions, nutrition)
│   │   ├── PlanDialog.tsx     # Modal: fresh ingredient input, camera upload, plan generation
│   │   ├── GroceryList.tsx    # Categorised checklist with cloud sync
│   │   └── Markdown.tsx       # Markdown renderer for recipe directions/notes
│   ├── lib/
│   │   ├── api.ts            # All API fetch wrappers — auto-attaches Firebase Bearer token
│   │   ├── types.ts          # TypeScript interfaces mirroring backend Pydantic models
│   │   ├── firebase.ts       # Firebase Client SDK init (from NEXT_PUBLIC_* env vars)
│   │   └── dateUtils.ts      # Week start calculation, date formatting, week shifting
│   ├── public/               # Static assets, PWA manifest, icons
│   ├── next.config.ts        # Next.js config + PWA (Workbox runtime caching)
│   ├── package.json          # Dependencies: next, react, firebase, @ducanh2912/next-pwa
│   └── .env.local            # Frontend secrets (DO NOT COMMIT — gitignored)
│
├── config/
│   └── meal-planner-db-*.json  # Firebase service account key (used by encode script, DO NOT COMMIT)
│
├── scripts/
│   └── encode_firebase_secret.py  # Base64-encodes the service account JSON for env vars / GitHub Secrets
│
├── Data/
│   └── *.paprikarecipes      # Paprika recipe export files — used as one-off imports to seed Firestore
│
├── .github/workflows/
│   └── deploy-backend.yml    # CI/CD: builds Docker image → pushes to Artifact Registry → deploys to Cloud Run
│
└── README.md                 # User-facing project overview & local setup instructions
```

---

## Backend Architecture (`backend/`)

### Entrypoint — `main.py`

- Uses FastAPI's **lifespan** context manager to initialise Firebase Admin SDK and Gemini client at startup.
- Mounts CORS middleware (currently `allow_origin_regex=".*"` — permissive for development).
- Registers four routers: `recipes`, `meal_plans`, `grocery`, `users`.
- Exposes `GET /health` for Cloud Run health checks.

### Configuration — `config.py`

- **Pydantic Settings** class that reads from `.env` (auto-detected).
- Firebase credentials can be provided as either a **file path** (`FIREBASE_SERVICE_ACCOUNT_PATH`) or a **Base64-encoded JSON string** (`FIREBASE_SERVICE_ACCOUNT_JSON`). The `firebase_credentials` property auto-detects and decodes.
- Key env vars: `GEMINI_API_KEY`, `ALLOWED_ORIGINS` (comma-separated), `PORT`, `PROJECT_DATA_DIR` (defaults to `~/Library/CloudStorage/Dropbox/Projects/Recipes/Recipes_plannerApp/Data` for Dropbox-synced project data outside the git repo).

### Authentication — `middleware/auth.py`

- **FastAPI dependency** `get_current_user` — extracts `Bearer <token>` from the `Authorization` header.
- Verifies the Firebase ID token via `firebase_admin.auth.verify_id_token()`.
- Returns the user's Firebase **UID** (string) on success, raises `401` on failure.
- **Every protected endpoint** uses `user_uid: str = Depends(get_current_user)`.

### Data Models — `models.py`

All request/response shapes are defined as Pydantic `BaseModel` classes, grouped by domain:

| Domain | Models |
|--------|--------|
| Recipes | `RecipeSlim`, `RecipeDetail`, `RecipeImageResponse` |
| Meal Plans | `MealPlanDay`, `MealPlanResponse`, `GeneratePlanRequest`, `ReplaceMealRequest` |
| Grocery | `GroceryListRequest`, `GroceryItem`, `GroceryCategory`, `GroceryListResponse`, `GroceryListStateResponse`, `GroceryListSyncRequest` |
| Users | `UserPreferences`, `UserProfile`, `RatingUpdate` |

### Routers — `routers/`

| Router | Prefix | Key Endpoints |
|--------|--------|---------------|
| `recipes.py` | `/api/recipes` | List all (slim), get detail by UID, get image (with optional thumbnail resizing via Pillow) |
| `meal_plans.py` | `/api/meal-plan` | Fetch by week, generate new plan (Gemini Pro), replace single day, vision ingredient extraction |
| `grocery.py` | `/api/grocery-list` | Generate categorised list (Gemini Flash), fetch active list, sync checked items |
| `users.py` | `/api/user` | Get profile (liked/disliked/preferences), update preferences, update ratings |

### Services — `services/`

| Service | Responsibility |
|---------|----------------|
| `firestore.py` | All Firestore CRUD. Initialises `firebase_admin` once. Handles recipe queries, meal plan storage, grocery list persistence, user profile auto-provisioning (creates user doc on first login). |
| `gemini.py` | Gemini API wrapper. `generate_meal_plan()` uses **Gemini 2.5 Pro** with a system prompt that injects inventory, liked/disliked recipes, dietary constraints, and the recipe catalogue. `replace_meal()` generates a single-day replacement excluding already-scheduled and disliked recipes. `extract_ingredients_from_image()` uses **Gemini 2.5 Flash** for vision. All responses are parsed from JSON (with markdown fence stripping). |
| `grocery_ai.py` | Sends raw ingredient blocks + pantry staples to **Gemini 2.5 Flash** with a detailed prompt to consolidate, de-duplicate, and categorise into supermarket aisles. |

### Important Patterns

- **Recipe filtering**: `_filter_recipes()` in `meal_plans.py` ranks recipes by ingredient word overlap with the user's inventory and caps at 150 to stay within Gemini's context window.
- **User auto-provisioning**: If `get_user_profile()` can't find a user document, it creates one automatically (fetching the email from Firebase Auth).
- **Thumbnail caching**: `recipes.py` maintains an in-memory `_thumb_cache` dict for resized recipe images. This resets on server restart.
- **LLM output parsing**: `_parse_json_response()` strips `` ```json `` fences before `json.loads()`. If Gemini returns malformed JSON, the endpoint will raise a 500.

---

## Frontend Architecture (`frontend/`)

### Framework & Stack

- **Next.js 15** with the **App Router** (`app/` directory).
- **React 19** with hooks (`useState`, `useEffect`, `useCallback`).
- **TypeScript** throughout (strict mode).
- **Custom CSS** only — no Tailwind, no component libraries. The design system lives entirely in `globals.css` (glassmorphism, dark mode, micro-animations, mobile-first responsive layout).
- **PWA** via `@ducanh2912/next-pwa` with Workbox runtime caching for API responses, images, and Google Fonts.
- **Outfit** Google Font loaded via `next/font/google`.

### Routing — `app/`

| Route | File | Description |
|-------|------|-------------|
| `/` | `app/page.tsx` | **Meal Plan view** — week carousel, recipe cards for each day, "Plan This Week" button |
| `/login` | `app/login/page.tsx` | Login/signup form (Firebase email/password) |
| `/profile` | `app/profile/page.tsx` | Dietary goals editor (calories, meal type, pantry staples, notes) |
| `/grocery` | `app/grocery/page.tsx` | Grocery list with categorised checkboxes, cross-device sync |
| `/recipes` | `app/recipes/page.tsx` | Searchable recipe library |

### Components — `components/`

| Component | Role |
|-----------|------|
| `AuthProvider.tsx` | React Context wrapping `onAuthStateChanged`. Redirects unauthenticated users to `/login`. Exposes `useAuth()` hook returning `{ user, loading }`. |
| `Navbar.tsx` | Fixed bottom navigation bar with four tabs: Meals, Grocery, Recipes, Profile. |
| `WeekCarousel.tsx` | Week navigation: shows Mon–Fri date range, arrow buttons shift by ±1 week. Auto-defaults to current week (or next week if today is Sat/Sun). |
| `RecipeCard.tsx` | Displays one day of the meal plan: lazy-loaded recipe image, name, AI reasoning, 👍/👎 rating buttons, "Replace" button triggering a replacement dialog. Past days are visually dimmed. |
| `RecipeSheet.tsx` | Bottom-sheet overlay with full recipe details (ingredients, directions rendered as Markdown, nutrition, source link). Loads recipe detail on demand. |
| `PlanDialog.tsx` | Modal for starting a new meal plan: text input for fresh ingredients, camera/photo upload (triggers Vision API), pantry staples, dietary preferences pre-filled from profile. |
| `GroceryList.tsx` | Renders the categorised grocery list with checkboxes. Syncs checked state to Firestore on every toggle. |
| `Markdown.tsx` | Lightweight Markdown-to-HTML renderer for recipe directions and notes (handles bold, italic, lists, headings). |

### Lib — `lib/`

| File | Purpose |
|------|---------|
| `api.ts` | **All API communication**. `apiFetch<T>()` auto-attaches the Firebase Bearer token. Wraps every backend endpoint with typed functions (`fetchRecipes`, `generateMealPlan`, `replaceMeal`, `extractIngredientsVision`, etc.). Uses `NEXT_PUBLIC_API_URL` env var for the backend base URL. |
| `types.ts` | TypeScript interfaces that **mirror** the backend Pydantic models 1:1. If you change a model in `models.py`, update `types.ts` to match. |
| `firebase.ts` | Firebase Client SDK initialisation. Reads `NEXT_PUBLIC_FIREBASE_*` env vars. Exports `auth` (Firebase Auth instance). |
| `dateUtils.ts` | Pure date functions: `getTargetWeek()` (smart week start), `shiftWeek()`, `formatLocalDate()`. All use local timezone — no UTC shifting. |

---

## Firestore Collections

| Collection | Document ID | Key Fields | Notes |
|------------|-------------|------------|-------|
| `recipes` | Recipe UID (from Paprika) | `uid`, `name`, `ingredients`, `directions`, `photo_data` (base64), `categories`, `nutritional_info`, `prep_time`, `cook_time`, `servings`, `source_url`, `notes` | Read-only in production. Seeded from Paprika exports in `Data/`. |
| `meal_plans` | Auto-generated | `user_id`, `week_start` (YYYY-MM-DD), `plan_data` (array of `{day, recipe_uid, reasoning}`), `inventory`, `datestamp` | Queried by `user_id` + `week_start`. One doc per user per week. |
| `grocery_lists` | User's Firebase UID | `categories` (array of `{name, items}`), `checked_items` (array of item key strings), `datestamp` | One doc per user. Overwritten on new list generation. |
| `users` | User's Firebase UID | `email`, `liked_recipes` (UID array), `disliked_recipes` (UID array), `preferences` (object) | Auto-provisioned on first API call. |

---

## AI / Gemini Integration

### Models Used

| Use Case | Model | Service Function |
|----------|-------|-----------------|
| 5-day meal plan generation | `gemini-2.5-pro` | `gemini.generate_meal_plan()` |
| Single meal replacement | `gemini-2.5-pro` | `gemini.replace_meal()` |
| Fridge/pantry image → ingredient list | `gemini-2.5-flash` | `gemini.extract_ingredients_from_image()` |
| Grocery list consolidation & categorisation | `gemini-2.5-flash` | `grocery_ai.generate_grocery_list()` |
| Generic fallback | `gemini-2.5-flash` | `gemini.call_gemini()` |

### Prompt Engineering Notes

- **Meal plan prompts** include: inventory (fresh + pantry), liked recipe names (for bias), disliked recipe names (hard ban), user preference notes, calorie target, meal structure, and a slim recipe catalogue (`uid`, `name`, `prep_time`).
- All prompts request **strict JSON output** with no markdown or commentary.
- The `_parse_json_response()` helper strips `` ```json `` fences as a safety net.
- **Recipe filtering** limits the candidate list to ~150 recipes (ranked by ingredient overlap) to manage token budget.

---

## Auth Flow

1. **Frontend**: User signs in via Firebase Client SDK (email/password) on `/login`.
2. **AuthProvider** listens to `onAuthStateChanged`, stores the `User` object in React context.
3. **On every API call**: `apiFetch()` in `lib/api.ts` calls `user.getIdToken()` and sends it as `Authorization: Bearer <token>`.
4. **Backend**: `get_current_user` dependency in `middleware/auth.py` verifies the token via Firebase Admin SDK, extracts the `uid`.
5. All data is scoped to the authenticated user's UID.

---

## Environment Variables

### Backend (`backend/.env`)

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | ✅ | Google AI API key for Gemini calls |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | ✅ (or `_PATH`) | Base64-encoded Firebase service account JSON |
| `FIREBASE_SERVICE_ACCOUNT_PATH` | ✅ (or `_JSON`) | Path to service account JSON file |
| `ALLOWED_ORIGINS` | ❌ | Comma-separated CORS origins (default: `http://localhost:3000`) |
| `PORT` | ❌ | Server port (default: `8080`) |
| `PROJECT_DATA_DIR` | ❌ | Path to local Dropbox-synced project data directory (default: `~/Library/CloudStorage/Dropbox/Projects/Recipes/Recipes_plannerApp/Data`) |

Use `scripts/encode_firebase_secret.py` to Base64-encode the service account key from `config/`.

### Frontend (`frontend/.env.local`)

| Variable | Required | Description |
|----------|----------|-------------|
| `NEXT_PUBLIC_API_URL` | ✅ | Backend base URL (`http://localhost:8080` for local dev) |
| `NEXT_PUBLIC_FIREBASE_API_KEY` | ✅ | Firebase client API key |
| `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN` | ✅ | Firebase auth domain |
| `NEXT_PUBLIC_FIREBASE_PROJECT_ID` | ✅ | Firebase project ID |
| `NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET` | ✅ | Firebase storage bucket |
| `NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID` | ✅ | Firebase messaging sender ID |
| `NEXT_PUBLIC_FIREBASE_APP_ID` | ✅ | Firebase app ID |

---

## Deployment Architecture

### Backend → Google Cloud Run

- **Trigger**: Push to `main` branch affecting `backend/**` (GitHub Actions: `.github/workflows/deploy-backend.yml`).
- **Pipeline**: Checkout → Google Auth (`GCP_SA_KEY` secret) → Build Docker image → Push to Artifact Registry (`europe-west2-docker.pkg.dev`) → Deploy to Cloud Run (`meal-planner-backend`, region `europe-west2`).
- **Runtime env vars** injected at deploy: `GEMINI_API_KEY`, `FIREBASE_SERVICE_ACCOUNT_JSON`, `ALLOWED_ORIGINS`.
- **GitHub Secrets required**: `GCP_PROJECT_ID`, `GCP_SA_KEY`, `GEMINI_API_KEY`, `FIREBASE_SERVICE_ACCOUNT_JSON`.

### Frontend → Firebase App Hosting

- Automatically built and deployed by **Firebase App Hosting** when changes merge to `main`.
- Public `NEXT_PUBLIC_*` env vars must be configured in the Firebase Console App Hosting dashboard or via `.env.production`.

---

## Local Development Quick Start

**Backend** (terminal 1):
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Create .env from .env.example with your keys
fastapi dev main.py --port 8080
```

**Frontend** (terminal 2):
```bash
cd frontend
npm install
# Create .env.local with NEXT_PUBLIC_* vars
npm run dev
```

Visit `http://localhost:3000`. Backend health check: `http://localhost:8080/health`.

---

## Coding Conventions

- **Backend**: Python 3.12, type hints throughout, Pydantic models for all API contracts, docstrings on all functions. Router files handle HTTP concerns only — business logic lives in `services/`.
- **Frontend**: TypeScript strict mode, React functional components with hooks, Next.js App Router conventions (`"use client"` for interactive pages). All API calls go through `lib/api.ts` — never call `fetch()` directly.
- **Styling**: Custom CSS only (no Tailwind, no CSS-in-JS). All styles in `globals.css`. Mobile-first responsive design with glassmorphism aesthetic.
- **Model sync**: `frontend/lib/types.ts` must stay in sync with `backend/models.py`. When adding or modifying an API field, update both files.
- **Auth**: Every new backend endpoint must use `Depends(get_current_user)`. The frontend's `apiFetch()` handles token attachment automatically.
- **AI responses**: Always parse through `_parse_json_response()` or equivalent fence-stripping. Never trust raw LLM output as valid JSON without sanitisation.

---

## Linear Issue Tracking (via MCP)

This project uses **Linear** for issue tracking, accessible via the `linear` MCP server. All tools are lazily loaded — use `call_mcp_tool` with `ServerName: "linear"` and the appropriate `ToolName`.

### Workspace & Team Context

| Field | Value |
|-------|-------|
| Workspace | `betterkitchen` |
| Team name | `BetterKitchen` |
| Issue prefix | `BET-` (e.g., `BET-42`) |

**Always pass `"team": "BetterKitchen"` when creating issues or listing statuses/labels** to scope operations to this project.

### Reading Issues

#### List issues — `list_issues`

```jsonc
// All open issues for BetterKitchen
{ "team": "BetterKitchen" }

// Filter by status
{ "team": "BetterKitchen", "state": "In Progress" }

// Filter by assignee (use "me" for the authenticated user)
{ "team": "BetterKitchen", "assignee": "me" }

// Filter by label
{ "team": "BetterKitchen", "label": "Bug" }

// Filter by priority (0=None, 1=Urgent, 2=High, 3=Medium, 4=Low)
{ "team": "BetterKitchen", "priority": 2 }

// Search by title/description text
{ "team": "BetterKitchen", "query": "grocery list" }

// Issues updated in the last 24 hours
{ "team": "BetterKitchen", "updatedAt": "-P1D" }

// Pagination (use cursor from previous response's hasNextPage)
{ "team": "BetterKitchen", "limit": 50, "cursor": "<cursor>" }
```

Key parameters: `team`, `assignee`, `state`, `label`, `priority`, `query`, `project`, `cycle`, `createdAt`, `updatedAt`, `limit` (max 250), `orderBy` (`createdAt` | `updatedAt`).

#### Get single issue — `get_issue`

```jsonc
// By issue identifier
{ "id": "BET-42" }

// With relations (blocking/blocked-by/duplicates)
{ "id": "BET-42", "includeRelations": true }
```

Returns full description, attachments, git branch name, and all metadata. Use this when `list_issues` truncates the description.

### Creating Issues

#### Create a new issue — `save_issue` (without `id`)

```jsonc
{
  "team": "BetterKitchen",       // Required
  "title": "Fix grocery list sync delay",  // Required
  "description": "When toggling a checkbox, the sync to Firestore can take 2-3s on slow connections.\n\n## Steps to reproduce\n1. Open grocery list\n2. Toggle any item\n3. Kill the app immediately\n4. Reopen — checkbox state is lost",
  "priority": 2,                 // 0=None, 1=Urgent, 2=High, 3=Medium, 4=Low
  "state": "Todo",               // Status name (see statuses below)
  "assignee": "me",              // User ID, name, email, or "me"
  "labels": ["Bug"],             // Label names or IDs
  "dueDate": "2026-06-13",       // ISO date
  "project": "RecipePlanner"        // Project name, ID, or slug (optional)
}
```

**Important rules:**
- `title` and `team` are **required** when creating.
- Do **not** pass `id` when creating — the ID is auto-generated.
- `description` uses **Markdown**. Use literal newlines, not `\n` escape sequences.
- To mention a user in the description: `@displayName`.

### Updating Issues

#### Update an existing issue — `save_issue` (with `id`)

```jsonc
// Change status
{ "id": "BET-42", "state": "In Progress" }

// Change priority and assignee
{ "id": "BET-42", "priority": 1, "assignee": "me" }

// Add labels (replaces all labels — include existing ones to keep them)
{ "id": "BET-42", "labels": ["Bug", "Frontend"] }

// Update description
{ "id": "BET-42", "description": "Updated description with more details..." }

// Mark as done
{ "id": "BET-42", "state": "Done" }

// Set parent (sub-issue)
{ "id": "BET-42", "parentId": "BET-10" }

// Add blocking relations (append-only — existing relations are never removed)
{ "id": "BET-42", "blocks": ["BET-43"], "blockedBy": ["BET-40"] }

// Remove blocking relations
{ "id": "BET-42", "removeBlocks": ["BET-43"] }

// Add link attachments (append-only)
{ "id": "BET-42", "links": [{"url": "https://github.com/...", "title": "Related PR"}] }
```

### Comments

#### List comments — `list_comments`

```jsonc
{ "issueId": "BET-42" }
```

#### Add a comment — `save_comment`

```jsonc
// New top-level comment
{ "issueId": "BET-42", "body": "Investigated this — the root cause is in `GroceryList.tsx` debounce logic." }

// Reply to an existing comment thread
{ "parentId": "<comment-id>", "body": "Good catch, I'll fix this in the next PR." }

// Update an existing comment
{ "id": "<comment-id>", "body": "Updated: the fix is in commit abc123." }
```

### Labels & Statuses

#### List available statuses — `list_issue_statuses`

```jsonc
{ "team": "BetterKitchen" }
```

Returns the workflow states (e.g., Backlog, Todo, In Progress, In Review, Done, Cancelled). Use the `name` field as the `state` value when creating/updating issues.

#### List available labels — `list_issue_labels`

```jsonc
// All labels in the workspace
{}

// Team-specific labels
{ "team": "BetterKitchen" }

// Search by name
{ "name": "Bug" }
```

#### Create a new label — `create_issue_label`

```jsonc
{
  "name": "Backend",
  "color": "#4A90D9",
  "description": "Backend API issues"
}
```

### Workflow Conventions

When working on this project, follow these conventions for Linear integration:

1. **Before starting work on a task**, check Linear for existing issues: `list_issues` with `team: "BetterKitchen"`.
2. **When implementing a feature or fix**, update the corresponding issue status to `In Progress`.
3. **When done**, move the issue to `Done` and add a comment summarising what was changed.
4. **Use labels** to categorise issues:
   - `Bug` — Defects and regressions
   - `Feature` — New functionality
   - `Frontend` / `Backend` — Layer affected
   - `AI/Gemini` — Issues related to AI prompts or responses
5. **Priority mapping**: `1=Urgent` (production broken), `2=High` (blocks other work), `3=Medium` (normal), `4=Low` (nice-to-have).
6. **Link PRs/commits** using the `links` field when updating issues after a fix is merged.

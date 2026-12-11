# Kanji Connection

**[Visit the official website](https://kanji-connection-frontend.vercel.app)**

Kanji Connection is a Thai-language web application for learning Japanese. It teaches kanji through shared components, visual patterns, and contrasts between similar characters. Structured lessons connect Japanese readings and Thai meanings to vocabulary and example sentences, then reinforce them through interactive practice.

## Learning features

- **Original lessons.** The 30 published lessons offer Guided Learning, which breaks each lesson into small groups with memory aids and optional quick checks, and Full Lesson, which presents the material in one view.
- **Kanji Explorer and comparison groups.** Search for characters by form, reading, or meaning, explore related vocabulary, and compare similar kanji side by side using 94 curated groups.
- **Categories and JLPT paths.** Browse topics such as food, travel, and Japanese counters, or study through the N5, N4, N3, N2, and N1 paths. Units combine kanji, vocabulary, and example sentences where available. Level browsing can include material from earlier levels.
- **Interactive quizzes.** Check answers, read explanations in Thai, see a score, and retry missed questions or start a new round. Published lessons and practice are available to guests.
- **Flashcards and account progress.** Signed-in learners can review kanji and JLPT vocabulary with spaced repetition, resume units, and view saved progress and quiz history when account writes are enabled.
- **Japanese audio.** Play VOICEVOX recordings for supported kanji readings, words, and sentences.

## Published content

Counts were checked on December 11, 2026 against the published database catalog, the unit practice generator, and the playback indexes.

- **Lessons and categories.** 30 original lessons, 94 comparison groups, and 9 categories with 56 units. The five JLPT paths add 488 units, for 544 category and JLPT units in addition to the original lessons.
- **Unique published records.** 2,388 kanji, 7,795 vocabulary entries, and 352 example sentences are published for public access. Kanji are counted by character and vocabulary by written form and reading. Each canonical record is counted once across the catalog.
- **Quizzes.** The 30 original lesson quizzes contain 450 stored multiple-choice questions. Each of the 544 category and JLPT units offers a generated practice quiz, with 277 questions across category units and 2,440 across JLPT units.
- **Audio.** The six playback indexes reference 10,782 distinct MP3 objects after deduplicating Storage paths. The original lesson index references 604 objects. Per-level audio counts below can overlap with other indexes.

| JLPT path | Units | Kanji in path / reference | Vocabulary in path / reference | Example sentences | Practice questions | Indexed MP3s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| N5 | 43 | 84 / 84 | 667 / 674 | 6 | 215 | 703 |
| N4 | 45 | 169 / 169 | 630 / 630 | 21 | 225 | 898 |
| N3 | 97 | 387 / 387 | 1,659 / 1,659 | 16 | 485 | 2,360 |
| N2 | 86 | 398 / 398 | 1,768 / 1,778 | 86 | 430 | 2,523 |
| N1 | 217 | 1,345 / 1,345 | 3,064 / 3,070 | 223 | 1,085 | 4,178 |

The first number is the published membership for that level. The second is the item count in the pinned OpenJLPT reference list. Across the five JLPT paths, the published memberships resolve to 2,383 distinct kanji records and 7,765 distinct vocabulary records. OpenJLPT is a community study reference. Kanji Connection has no official JLPT certification, and these figures do not guarantee exam coverage. [OpenJLPT source notice](https://raw.githubusercontent.com/evanclan/OpenJLPT/0d1d3410bec90bd4098a7c72de820543cb4f707c/NOTICE.md)

## Technology stack

| Area | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite, React Router, TanStack Query, Tailwind CSS, Motion, Radix UI Select, Lucide React, Supabase JS |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Data and authentication | PostgreSQL, Supabase Authentication, Supabase Storage, Cloudflare Turnstile |
| Hosting and audio | Separate Vercel projects for the frontend and API, VOICEVOX for audio generation |
| Development checks | Vitest, Testing Library, Playwright, pytest, ESLint, Ruff |

## Architecture

The React frontend calls the FastAPI API for published content and account data. FastAPI reads from PostgreSQL, applies publication and ownership rules, and grades quiz answers. Original lessons, categories, and JLPT paths link to shared kanji and vocabulary records so a character or word can appear in several contexts without creating duplicate entries.

The browser signs in through Supabase Auth and sends its access token to FastAPI for account requests. VOICEVOX generates audio ahead of time. The frontend uses playback indexes to locate and stream MP3s from Supabase Storage. [System architecture](docs/architecture/ARCHITECTURE.md) · [API reference](docs/architecture/API.md) · [Japanese audio guide](docs/guides/JAPANESE_AUDIO.md)

## Authentication and security

- **Email accounts.** Supabase Auth handles email and password sign-in, registration, email confirmation, and password recovery. When CAPTCHA is configured, the frontend collects Cloudflare Turnstile tokens for sign-in, sign-up, and password reset. Supabase Auth verifies the tokens.
- **Password checks.** The frontend requires at least 12 characters for new passwords and rejects email matches and selected weak patterns. Supabase enforces the minimum configured in its Auth settings, which must be set to 12 to match the frontend. The custom email and weak-pattern checks run in the frontend.
- **Account isolation.** FastAPI verifies the Supabase bearer token, derives the account ID from it, and scopes progress, quiz attempts, and review data to that account. Supabase-backed migrations add PostgreSQL row-level security policies for account data. API ownership checks also apply when the backend database role can bypass those policies. [Accounts and progress](docs/guides/AUTH_AND_PROGRESS.md) · [Security boundaries](docs/architecture/SECURITY.md)

## Project structure

| Path | Contents |
| --- | --- |
| `frontend/` | React application, playback indexes, and browser tests |
| `backend/` | FastAPI application, migrations, and backend tests |
| `content/` | Content schema, JLPT source inputs, and dataset notices |
| `docs/` | Setup guides and technical documentation |
| `scripts/` | Content preparation, audio generation, and verification tools |

## Getting started

Install **Node.js 22.x (22.12 or newer)**, npm, and **Python 3.13**. The public sample runs without a Supabase project or credentials. The full published catalog is served in database mode from a configured PostgreSQL database.

From the repository root on macOS or Linux, start the sample API.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
CONTENT_SOURCE=sample ENABLE_USER_WRITES=false ../.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, start the frontend from the repository root.

```sh
cd frontend
npm ci
npm run dev
```

Leave `VITE_API_URL` unset or empty to use Vite's local API proxy. Open the [local website](http://127.0.0.1:5173) or [interactive API documentation](http://127.0.0.1:8000/docs). For Windows PowerShell commands and other development modes, see the [getting started guide](docs/guides/GETTING_STARTED.md).

### Environment variables

| Variable | Purpose |
| --- | --- |
| `CONTENT_SOURCE` | Selects `sample` or `database` for the API. |
| `DATABASE_URL` | Server-only PostgreSQL connection string required in database mode. |
| `CORS_ORIGINS` | JSON array of exact frontend origins allowed to call the API across origins. |
| `SUPABASE_URL` | Supabase project origin used by the API for token verification. |
| `SUPABASE_JWT_AUDIENCE` | Expected token audience, which defaults to `authenticated`. |
| `SUPABASE_PUBLISHABLE_KEY` | Optional backend public key for legacy HS256 token verification through Supabase Auth. |
| `ENABLE_USER_WRITES` | Backend switch for saving account data. Defaults to `false`. |
| `VITE_API_URL` | Public API origin, required for a production build. |
| `VITE_SUPABASE_URL` | Public Supabase project origin for browser Auth and audio, required for a production build. |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | Public publishable or legacy anon key, required for a production build. |
| `VITE_TURNSTILE_SITE_KEY` | Optional public site key. Configure the Turnstile secret in Supabase Auth. |

Use exact HTTPS origins for production `VITE_API_URL` and `VITE_SUPABASE_URL`. Keep database credentials and other secrets out of browser configuration. From `frontend/`, run `npm run build:demo` for a local build that works with the sample API or `npm run build` for a configured production build. [Frontend example](frontend/.env.example) · [Backend example](backend/.env.example) · [Environment guide](docs/guides/ENVIRONMENT.md) · [Database guide](docs/guides/DATABASE.md) · [Deployment guide](docs/guides/DEPLOYMENT.md) · [Testing guide](docs/guides/TESTING.md)

## Project status

- **Implemented in the repository.** The original lesson experience, category and JLPT N5–N1 paths, generated unit practice, level-based flashcards, account progress, and audio playback are implemented in the frontend and backend.
- **Verified on the public site on December 11, 2026.** The public API listed the 30 original lessons, 9 categories, and all five JLPT paths. The deployed frontend rendered the N1 path and opened a unit in Guided Learning and Full Lesson modes. The live API returned N1 practice questions and graded an answer, and an N1 audio control fetched an MP3. The progress endpoint required sign-in. Live verification covered guest access, with signed-in persistence, password recovery, and CAPTCHA enforcement outside that check. [Official website](https://kanji-connection-frontend.vercel.app)

## Copyright and usage

**All rights reserved.** The project's source code is available for portfolio and evaluation purposes. Copying, modification, redistribution, or commercial reuse requires permission from the copyright holder, subject to applicable law and GitHub's terms. Third-party materials remain subject to their respective licenses. See the [third-party notices](docs/guides/THIRD_PARTY.md).

- **JLPT reference and dictionary data.** Credit OpenJLPT, Jonathan Waller (Tanos) for the level lists, and the Electronic Dictionary Research and Development Group (EDRDG) for JMdict and KANJIDIC2. When redistributing covered data, retain attribution and license notices, indicate changes, and apply CC BY-SA 4.0 to covered adaptations. These terms apply to the covered datasets. [OpenJLPT notice](https://raw.githubusercontent.com/evanclan/OpenJLPT/0d1d3410bec90bd4098a7c72de820543cb4f707c/NOTICE.md) · [EDRDG license](https://www.edrdg.org/edrdg/licence.html) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
- **Tatoeba sentences.** The N1 corpus file lists the source ID, contributor, and license for each included Tatoeba sentence. Preserve applicable attribution and follow the listed terms, CC BY 2.0 FR or CC0 1.0. [N1 dataset notice](content/jlpt-n1/NOTICE.md) · [Tatoeba licensing](https://tatoeba.org/en/downloads)
- **Japanese audio.** `VOICEVOX:四国めたん` (Shikoku Metan, Normal). [VOICEVOX terms](https://voicevox.hiroshiba.jp/term/) · [Voice-library terms](https://zunko.jp/con_ongen_kiyaku.html)

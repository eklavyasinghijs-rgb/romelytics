# RomeLytics: NLP-Based Sentiment Analysis of Rome Airbnb Hotel Reviews

**A Project Report submitted in partial fulfilment of the requirements for the degree of**

**Bachelor of Science in Information Technology / Computer Science**

**(University of Mumbai)**

**Academic Year: 2025–2026**

---

| Field | Details |
|---|---|
| Project Title | RomeLytics – NLP-Based Sentiment Analysis of Rome Airbnb Hotel Reviews |
| Student Name | _<Your Name>_ |
| Roll Number | _<Your Roll Number>_ |
| Class / Semester | _<Class / Semester>_ |
| Guide | _<Guide Name>_ |
| Department | _<Department Name>_ |
| College | _<College Name>_ |
| University | University of Mumbai |

---

## Certificate

This is to certify that the project entitled **"RomeLytics: NLP-Based Sentiment Analysis of Rome Airbnb Hotel Reviews"** is a bonafide record of the work carried out by **_<Your Name>_** under my guidance and supervision, in partial fulfilment of the requirements for the award of the degree of Bachelor of Science in Information Technology / Computer Science of the University of Mumbai.

The work presented in this report is original and has not been submitted earlier for any other degree or diploma.

| | |
|---|---|
| **Project Guide** | **Head of Department** |
| _<Name and Signature>_ | _<Name and Signature>_ |

| | |
|---|---|
| **Internal Examiner** | **External Examiner** |
| _<Name and Signature>_ | _<Name and Signature>_ |

**Date:** _<Date>_
**Place:** _<Place>_

---

## Declaration

I declare that this project report is my own work. I have not copied it from any other student or source. All sources of information that I used are listed in the References section. This report has not been submitted for any other degree or diploma.

**Name:** _<Your Name>_
**Signature:** _<Signature>_
**Date:** _<Date>_

---

## Acknowledgement

I thank my project guide, _<Guide Name>_, for guidance, feedback, and support during this project. I thank the Head of Department and the faculty of _<Department Name>_, _<College Name>_, for their help. I also thank the **Inside Airbnb** project for making the Rome data set publicly available, and the open-source communities behind Python, FastAPI, NLTK, Hugging Face, ONNX Runtime, and TiDB for their tools.

---

## Abstract

RomeLytics is a web application that reads guest reviews of Rome Airbnb listings and gives each review a **sentiment score**. A score above zero means the review is positive, a score below zero means it is negative, and a score near zero means it is neutral. The system also gives every listing a combined score, a positive / neutral / negative review split, and a rank.

The project uses the public Inside Airbnb Rome data set. It contains **37,451 listings** and **2,622,221 reviews**. Most reviews are written in English, but many are in Italian, Spanish, German, French, or Portuguese. A **language detector** finds the language of each review. English reviews are scored by a **custom sentiment lexicon** with negation and contrast rules, plus **VADER** from NLTK. Other supported languages are scored by a custom lexicon and a **multilingual transformer model** (ONNX, CPU) that gives a polarity value. Every language gets a **hybrid score**.

The scored data (2,552,952 review rows) is stored in a MySQL-compatible cloud database (**TiDB Cloud**). A **FastAPI** backend serves the data through a JSON API. A single-page frontend, built with plain HTML, CSS, and JavaScript, shows a hotel list with filters, a hotel detail page, and a step-by-step view that explains how the NLP scored each review. The application is packed in **Docker** and deployed on **Render** at `https://romelytics.onrender.com`.

---

## Table of Contents

1. **Chapter 1 – Introduction**
2. **Chapter 2 – Literature Survey**
3. **Chapter 3 – System Analysis**
4. **Chapter 4 – System Design**
5. **Chapter 5 – Implementation**
6. **Chapter 6 – Testing**
7. **Chapter 7 – Results and Discussion**
8. **Chapter 8 – Conclusion and Future Scope**
9. **References**
10. **Appendix** (API reference, environment variables, code map, sample input/output)

---

## List of Figures

| No. | Figure |
|---|---|
| 4.1 | System architecture |
| 4.2 | Data flow diagram – Level 0 (context) |
| 4.3 | Data flow diagram – Level 1 |
| 4.4 | Entity-Relationship diagram |
| 4.5 | Sequence diagram – open hotel and explain review |
| 4.6 | NLP scoring pipeline (flowchart) |
| 4.7 | Deployment diagram |

## List of Tables

| No. | Table |
|---|---|
| 3.1 | Existing system vs proposed system |
| 4.1 | Database tables and row counts |
| 4.2 | `review_sentiment` columns |
| 4.3 | `listing_sentiment` columns |
| 4.4 | API endpoints |
| 5.1 | Sentiment lexicon sizes per language |
| 5.2 | Hybrid score rules |
| 6.1 | Test cases |
| 7.1 | Verified data counts |

---

# Chapter 1 – Introduction

## 1.1 Overview

Tourists read many reviews before they book a room. Reading hundreds of reviews by hand is slow. A sentiment analysis system solves this problem. It reads review text and turns it into a number that shows if the guest was happy or unhappy.

**RomeLytics** is such a system for Rome listings on Airbnb. It collects the listing data and review text, detects the language of each review, scores the sentiment, stores the results in a database, and shows them in a web app. A user can:

- See all 37,451 listings with their sentiment scores.
- Filter listings by name, neighbourhood, room type, and minimum number of reviews.
- Sort listings by a fair **ranked score**.
- Open a listing to see its average scores, review split, and review list.
- Click a review to see **each NLP step**: tokens, stems, negations, clauses, lexicon matches, VADER or model score, and the final hybrid score.

The project is deployed online, so the user only needs a browser.

## 1.2 Problem Statement

Airbnb reviews are plain text. A normal database query cannot tell if "The room was not clean" is positive or negative. Three problems make the task hard:

1. **Scale.** There are more than 2.6 million reviews. Manual reading is not possible.
2. **Language.** Rome gets guests from many countries. Reviews are written in several languages, and some contain a machine translation appended after the original text.
3. **Tricky language.** Words like *not*, *never*, *but*, and *however* change the meaning of a sentence. A single lucky review can also make a hotel look like the best hotel, even if it has only one review.

## 1.3 Objectives

1. Build and clean a listings and reviews data set for Rome from public Inside Airbnb data.
2. Design a language detection method for short hotel reviews.
3. Build a sentiment engine that combines a custom lexicon, VADER (for English), and a multilingual machine learning model (for other languages).
4. Store all scored data in a cloud MySQL-compatible database.
5. Build a FastAPI backend with health, meta, hotel list, hotel detail, review explanation, and photo endpoints.
6. Build a simple and fast frontend that explains the NLP steps to a normal user.
7. Deploy the app with Docker on a public URL.
8. Keep the system free to run for a student project.

## 1.4 Scope

**In scope:**

- Rome Airbnb listings and their reviews only.
- Sentiment at review level and listing level.
- Monthly sentiment aggregation in the database.
- Web dashboard for search, ranking, detail view, and NLP explanation.
- Cloud deployment.

**Out of scope:**

- No user accounts or login.
- No live Airbnb scraping. Data comes from a static snapshot.
- No booking or payment features.
- No model training. The project uses a pre-trained open model.
- No fake review detection.

## 1.5 Organisation of the Report

- **Chapter 1** gives the idea, problem, goals, and scope.
- **Chapter 2** reviews related work and tools.
- **Chapter 3** analyses the current system, the new system, and feasibility.
- **Chapter 4** explains the design with diagrams and database tables.
- **Chapter 5** explains the implementation of each module.
- **Chapter 6** lists the tests that were run.
- **Chapter 7** shows results.
- **Chapter 8** gives the conclusion and future scope.

---

# Chapter 2 – Literature Survey

## 2.1 Sentiment Analysis

Sentiment analysis is the use of text analytics to find if a piece of text is positive, negative, or neutral. There are three common methods:

1. **Lexicon-based (dictionary) methods.** A list of words with known polarity is matched against the text. The method is fast and easy to explain. A weakness is that it handles sarcasm and context poorly.
2. **Rule-based enhancements.** Rules for negation ("not good" means negative) and contrast ("good but dirty" is mostly negative) improve the lexicon method.
3. **Machine learning methods.** A model trained on labelled texts learns patterns from data. Transformer models, such as BERT-family models, give strong results on many languages, but they are slower on a CPU.

RomeLytics uses a **hybrid** of methods. It keeps the transparency of the lexicon and adds a model for non-English text.

## 2.2 VADER

VADER (Valence Aware Dictionary and sEntiment Reasoner) is a rule-based sentiment tool from NLTK. It gives four values: positive, neutral, negative, and a **compound** score between −1 and +1. It is fast and works well on short social-style text. It is designed mainly for English.

## 2.3 Multilingual Transformer Model

The project uses `Horizon-Labs/multilingual-sentiment-small` from Hugging Face. It is an Apache-2.0 licensed sequence classifier. It gives three probabilities: negative, neutral, and positive. The project converts them into a **polarity**:

> polarity = P(positive) − P(negative)

The value is in [−1, +1]. The model is exported to **ONNX** and quantized, which makes CPU inference much faster. On the test laptop (AMD Ryzen 5 7520U), torch inference was about **4 reviews/second**. With ONNX quantized and 4 sessions, it reached about **19 reviews/second**.

## 2.4 Inside Airbnb Data

Inside Airbnb is a public data project that publishes Airbnb listing and review data for many cities. For Rome, the data includes `listings.csv.gz` (listing details, location, room type, price, host details, picture URL, description) and `reviews.csv.gz` (review ID, listing ID, date, reviewer name, and review comment). Many non-English reviews have the original text, then `<br/><br/>`, then an English machine translation. RomeLytics cuts the appended translation before scoring, because the original text is enough and is shorter to process.

## 2.5 Existing Tools and Libraries Used

| Tool | Use in the project |
|---|---|
| Python 3.11 | Main language for backend and data scripts |
| FastAPI + Uvicorn | Web API and ASGI server |
| SQLAlchemy + PyMySQL | Database access from the API |
| Pandas + NumPy | Data loading and batch processing |
| NLTK | Porter stemmer, VADER, `langdetect` support |
| langdetect | Language detection support (with a seed for repeatable results) |
| Hugging Face Transformers + Hub | Tokenizer and model download |
| ONNX Runtime | Fast CPU inference of the model |
| Docker | Packaging the app for deployment |
| TiDB Cloud | Managed MySQL-compatible cloud database |
| Render | Cloud hosting of the Docker app |
| HTML / CSS / JavaScript | Frontend single-page app |

---

# Chapter 3 – System Analysis

## 3.1 Existing System

Before this project, the available method was manual reading. A user opens each listing on Airbnb and reads reviews one by one. A simple alternative is to look only at the star rating. Star ratings miss the text content: two listings with the same 4.5 rating can have very different complaints.

Problems with the existing system:

- Slow and tiring for many reviews.
- Not possible to compare thousands of listings.
- No language support for mixed-language reviews.
- No summary of positive and negative points.
- A listing with one 5-star text review looks as good as a listing with 500 good reviews.

## 3.2 Proposed System

RomeLytics stores the full scored data in a cloud database and shows it in one web page. Users can filter, sort, and compare listings. The system shows the review split and explains each review score step by step.

| Point | Existing manual method | Proposed RomeLytics system |
|---|---|---|
| Speed | Minutes per listing | Results in under a second |
| Scale | Few listings | 37,451 listings, 2.55 M scored reviews |
| Language | Reader must know the language | Detects 6 languages + "other" |
| Fair ranking | No | Yes, Bayesian ranked score |
| Explanation | None | 9-step NLP breakdown for each review |
| Access | Airbnb website | Any browser at a public URL |
| Cost | Free but slow | Free hosting plan |

## 3.3 Feasibility Study

### 3.3.1 Technical Feasibility

All components are available as free and open-source tools. Python and FastAPI are stable. The model is pre-trained, so no GPU is needed for training. ONNX Runtime gives good CPU speed for a one-time batch scoring job. TiDB Cloud offers a free tier with enough space for about 2.6 million short review rows.

### 3.3.2 Economic Feasibility

- Software cost: **zero** (open-source tools).
- Database cost: **zero** on the free TiDB Cloud starter tier used for this project.
- Hosting cost: **zero** on the Render free plan. The trade-off is that the server sleeps after about 15 minutes of no traffic, so the first request can take up to a minute.
- Photo bandwidth: **zero**, because the API redirects the browser to the original Airbnb image CDN and does not download photos on the server.

### 3.3.3 Operational Feasibility

The web app runs in a browser on a phone or a laptop. No installation is needed for the end user. The interface uses simple labels: hybrid score, positive/neutral/negative, and ranked score. A normal user can understand the output without knowing NLP.

## 3.4 Hardware and Software Requirements

**Development machine:**

- Windows laptop with AMD Ryzen 5 7520U, 4 cores / 8 threads.
- Python 3.11, Docker Desktop (MySQL 8.1 container), Git.
- Internet connection with access to Hugging Face and TiDB Cloud.

**Server (production):**

- Docker container on Render (Python 3.11-slim base image).
- 512 MB RAM class free instance, Singapore region.

**User side:**

- Any modern browser (Chrome, Edge, Firefox, Safari).
- No extra software.

---

# Chapter 4 – System Design

## 4.1 System Architecture

The system has four layers:

1. **Data preparation (offline)** – Python scripts clean data, detect language, score sentiment, and build aggregates.
2. **Database** – TiDB Cloud stores `listings`, `reviews`, `review_sentiment`, `listing_sentiment`, and `sentiment_monthly`.
3. **Backend API** – FastAPI reads from the database, computes ranked scores, caches common responses, and serves the frontend.
4. **Frontend** – HTML, CSS, and JavaScript single-page app that calls the API with `fetch`.

```
 Figure 4.1 – System architecture

  OFFLINE (run once)                       ONLINE (run every request)
  ------------------                       ---------------------------
  Inside Airbnb CSV files                  Browser (frontend: index.html,
        |                                            app.js, styles.css)
        v                                                 |  fetch JSON
  setup_db.py / enrich_details.py                         v
        |                                           FastAPI backend (app.py)
        v                                                 |  SQL
  language_detect.py + model_sentiment.py                 v
        |                                           TiDB Cloud (MySQL protocol)
        v                                                 ^
  rebuild_multilingual.py  -------------------------------+
        |  (30-60 min batch job, CPU)
        v
  Local MySQL (romelytics_ml)
        |
        v
  migrate_to_tidb.py  -->  TiDB Cloud (romelytics_ml)
```

## 4.2 Data Flow Diagrams

### 4.2.1 Level 0 (Context Diagram)

```
 Figure 4.2 – Context diagram

         +-------------------------+
         |                         |
 User -->|   RomeLytics System     |--> Hotel list / scores / reviews /
         |                         |    NLP explanation / redirect to photo
         +-------------------------+
              ^              ^
              |              |
    API key / credits    Inside Airbnb data (offline load)
```

External entities: **User** (browser) and **Inside Airbnb** (data source for the offline pipeline).

### 4.2.2 Level 1

```
 Figure 4.3 – Level 1 DFD

 User
  |
  | filters, search, page
  v
 [1.0 Hotel Search] --query--> (D1 listings, D2 listing_sentiment)
  |                               ^
  | hotel list                    |
  v                               |
 User                            (D5 memory cache: meta, hotel_prior)
  |
  | click hotel
  v
 [2.0 Hotel Detail] ---------> (D3 review_sentiment)
  |  hotel + review page
  v
 User
  |
  | click review
  v
 [3.0 Review Explain] ----> explain_review_v2() (live, on CPU)
  |  9-step NLP breakdown
  v
 User
  |
  | photo request
  v
 [4.0 Photo Redirect] ----> (D1 listings.picture_url) --> 302 to Airbnb CDN
```

Data stores:

- **D1** `listings` – hotel details and photo URL.
- **D2** `listing_sentiment` – per-hotel averages, split, rank.
- **D3** `review_sentiment` – one row per scored review.
- **D4** `sentiment_monthly` – monthly trend.
- **D5** in-memory cache with 10-minute time-to-live.

## 4.3 Entity-Relationship Diagram

```
 Figure 4.4 – ER diagram

 +-------------------+          +---------------------+
 | listings          | 1      * | reviews             |
 | PK id             |----------| listing_id (FK)     |
 | name              |          | review_date         |
 | neighbourhood_... |          | ym                  |
 | room_type         |          +---------------------+
 | price, rating     |
 | host_*            | 1      * +---------------------+
 | picture_url       |----------| review_sentiment    |
 | listing_url       |          | FK review_id (PK)   |
 | description       |          | FK listing_id       |
 | accommodates, ... |          | comments            |
 +-------------------+          | lexical_score       |
        | 1                     | vader_compound      |
        |                       | model_polarity      |
        | *                     | hybrid_score        |
 +-------------------+          | sentiment           |
 | listing_sentiment |          | language            |
 | FK listing_id (PK)|          +---------------------+
 | review_count      |                    |
 | avg_*, pos/neg    |                    | grouped by month
 | rank_hybrid       |                    v
 +-------------------+          +---------------------+
                                | sentiment_monthly   |
                                | PK ym               |
                                | review_count, avg_* |
                                +---------------------+
```

**Cardinality:**

- One listing has many reviews. One listing has many rows in `review_sentiment`.
- Each `review_sentiment` row belongs to exactly one listing. `review_id` is the primary key.
- Each listing has at most one row in `listing_sentiment`.
- `sentiment_monthly` is an independent aggregate table keyed by `YYYY-MM`.

## 4.4 Database Design

### 4.4.1 Tables and Row Counts

| Table | Rows (in TiDB Cloud `romelytics_ml`) | Purpose |
|---|---:|---|
| `listings` | 37,451 | Hotel details, location, room type, price, photo URL, description |
| `reviews` | 2,622,221 | Review date rows for time analysis |
| `review_sentiment` | 2,552,952 | Scored reviews with text and all NLP values |
| `listing_sentiment` | 32,048 | Averages and counts per listing, plus rank |
| `sentiment_monthly` | 197 | Monthly averages for trend analysis |

### 4.4.2 `review_sentiment` Columns

| Column | Type | Meaning |
|---|---|---|
| `review_id` | BIGINT PK | Inside Airbnb review ID |
| `listing_id` | BIGINT | Hotel ID |
| `review_date` | DATE | Date of the review |
| `comments` | MEDIUMTEXT | Review text (original part) |
| `pos_hits`, `neg_hits`, `neu_hits` | FLOAT | Weighted lexicon hit sums |
| `lexicon_hits_total` | FLOAT | Total weighted hits |
| `lexical_score` | FLOAT | (pos − neg) / total, in [−1, 1] |
| `vader_neg`, `vader_neu`, `vader_pos`, `vader_compound` | FLOAT | VADER values (English only) |
| `hybrid_score` | FLOAT | Final score in [−1, 1] |
| `sentiment` | VARCHAR(10) | positive / neutral / negative |
| `vader_sentiment` | VARCHAR(10) | VADER-only label (English) |
| `language` | VARCHAR | Detected language code |
| `model_polarity` | FLOAT | Model polarity for non-English reviews |
| `model_label` | VARCHAR | Model label for non-English reviews |

Indexes on `review_sentiment`: `(listing_id, review_date)` for newest-first lists, and `(listing_id, hybrid_score)` for best/worst lists.

### 4.4.3 `listing_sentiment` Columns

| Column | Meaning |
|---|---|
| `listing_id` | Hotel ID (PK) |
| `review_count` | Number of scored reviews |
| `avg_lexical`, `avg_vader`, `avg_hybrid` | Averages of the review scores |
| `positive`, `neutral`, `negative` | Count of reviews in each class |
| `pos_share`, `neg_share` | Share of positive / negative reviews |
| `rank_hybrid` | Rank by average hybrid score (stored at build time) |

### 4.4.4 Ranked Score (Bayesian Average)

A plain average is unfair to hotels with few reviews. RomeLytics uses a **Bayesian average** with prior weight `m = 10`:

> ranked_score = (n × avg_hybrid + m × G) / (n + m)

Here `n` is the hotel's review count, and `G` is the global review-weighted average hybrid score. A hotel with 1 review is pulled strongly toward `G`. A hotel with 200 reviews is pulled only slightly. The API computes `G` once and caches it for 10 minutes.

## 4.5 API Design

The backend exposes these REST endpoints:

| Method | Path | Main query parameters | Returns |
|---|---|---|---|
| GET | `/api/health` | – | `{"status":"ok","database":"romelytics_ml"}` |
| GET | `/api/meta` | – | Neighbourhood list, room types, global totals (cached) |
| GET | `/api/hotels` | `q`, `neighbourhood`, `room_type`, `superhost`, `min_reviews`, `sort`, `page`, `page_size` | Paged hotel list with scores |
| GET | `/api/hotels/{id}` | `sort`, `page`, `page_size` | Hotel details, sentiment summary, paged reviews |
| GET | `/api/review/{review_id}` | – | Review, hotel, 9-step NLP explanation |
| GET | `/api/photo/{id}` | – | 302 redirect to the Airbnb image CDN |
| GET | `/` and `/static/*` | – | Frontend files |

Input safety: all SQL uses bound parameters. Search text escapes `%`, `_`, and `\` before a `LIKE`. `page_size` is limited to 60 for hotels and 100 for reviews.

## 4.6 Frontend Design

The frontend is a single page with two views:

1. **List view:** summary strip (hotels, reviews scored, average hybrid), filter bar, hotel grid (24 per page), pager. Each card shows a photo, hybrid badge, ranked / hybrid / lexical / VADER scores, and a positive / neutral / negative bar.
2. **Detail view:** hotel photo and facts, score boxes, NPL rank, review split, description, Airbnb link, and a paged review list. Clicking a review opens the **NLP explanation panel**.

Small design points:

- Photos use `loading="lazy"` and `decoding="async"`. If a photo fails, a text fallback block shows the room type.
- All text is escaped before it is added to the DOM, to prevent script injection from review text.
- Review search input is debounced by 300 ms.
- The page keeps the list scroll position when the user goes back from a hotel.

## 4.7 Deployment Design

```
 Figure 4.7 – Deployment diagram

 GitHub repo (main branch)
        |
        | docker build from Dockerfile
        v
 Render service "romelytics" (Singapore, free plan, Docker)
        |  env vars: ROMELYTICS_DB_HOST/PORT/USER/PASSWORD/NAME/SSL
        |  health check: /api/health
        v
 TiDB Cloud cluster (TLS, port 4000, database romelytics_ml)

 User browser --> https://romelytics.onrender.com --> Render container
                                              |
                                              +--> TiDB Cloud
                                              |
                                              +--> 302 --> a0.muscache.com (photo CDN)
```

The service does **not** auto-deploy on push. A deploy is started with the Render API after the code is ready. This prevents a half-finished change from going live.

---

# Chapter 5 – Implementation

## 5.1 Data Preparation

### 5.1.1 Source Files

The project uses the Inside Airbnb Rome snapshot:

- `listings.csv.gz` – full listing details, including `picture_url`, `description`, `listing_url`, `bathrooms_text`.
- `reviews.csv.gz` – review ID, listing ID, date, and comment text.

The cleaned working files are `listings_clean.csv` and `reviews_clean.csv`. The raw files are used again for the full multilingual rebuild, because the first version removed some listings (for example, listings with mostly Italian reviews). The new build adds them back.

### 5.1.2 Loading to MySQL

`backend/setup_db.py`:

1. Creates the database with `utf8mb4` character set.
2. Drops and rebuilds the `listings` table, then inserts rows with Pandas `to_sql` in chunks of 2,000.
3. Drops and rebuilds the `reviews` table, then loads 2.5 million rows with `LOAD DATA LOCAL INFILE`. This is much faster than row-by-row inserts.
4. Calls `enrich_details.py` to add photos, descriptions, URLs, bathroom text, and other detail columns from the full listings file.
5. Prints final table counts.

## 5.2 Language Detection (`language_detect.py`)

Language detection is hard on short reviews like "Perfect!" or "Tutto bene". The project uses a **two-signal** method:

1. **Marker word scoring.** Each language has a list of *strong* marker words (2 points) and *weak* marker words (1 point). For example, `appartamento`, `pulita`, `grazie` are Italian markers; `clean`, `host`, `apartment` are English markers.
2. **`langdetect` library.** It gives a language and a probability.

Rules for the final decision:

- First, take only the **lead text**: the part before `<br>` (the original review), cut to 350 characters.
- If less than 70% of letters are Latin script (for example, Chinese or Russian text), return **`other`**.
- If `langdetect` is very sure (p ≥ 0.85) about a supported language, use it.
- If `langdetect` is fairly sure (p ≥ 0.60) and the markers do not strongly disagree, use it.
- If one language's marker score is at least 6 and clearly ahead of the `langdetect` answer by 2 points, use the marker winner.
- If `langdetect` gives a supported language, use it. Otherwise return `other`.

Supported codes: `en`, `es`, `de`, `it`, `fr`, `pt`, `other`. The detector is seeded (`DetectorFactory.seed = 0`) so the same text always gets the same result. This matters for a batch job that can be stopped and resumed.

## 5.3 Sentiment Engine (English and Multilingual)

### 5.3.1 Text Cleaning and Tokenization

1. Remove HTML tags (for example, `<br/>`) with a regular expression.
2. Convert to lower case.
3. For English: remove apostrophes inside words (`don't` → `dont`), keep only `[a-z]+` tokens, then apply the **Porter stemmer** (`cleaning` → `clean`).
4. For other languages: keep all Unicode letters.

Removing apostrophes fixes a known English bug. Earlier, `don't` became two tokens (`don`, `t`), so the negation list did not see it. After cleaning, `don't` becomes `dont`, which is in the negation list.

### 5.3.2 Clauses and Weights

Reviews often say "The room was clean **but** the street was noisy." The text is split at contrast words (`but`, `however`, `though`, `although`, `yet`, `still`, `except`, and the same idea in each language). Each clause gets a weight:

- Single clause: weight **1.0**.
- Two or more clauses: all clauses before the last get **0.8**; the **last clause gets 1.4**.

This rule reflects the common pattern in reviews: the last point is often the writer's main conclusion.

### 5.3.3 Lexicon Scoring

For each clause:

- Walk through the tokens.
- If the token is a **negation** (`not`, `never`, `nothing`, `dont`, ...), set a counter to **4**. The next 4 tokens flip their polarity.
- If the previous token is an **intensifier** (`very` ×1.3, `extremely` ×1.5, `really` ×1.2, ...), multiply the word's weight.
- If the token is a positive lexicon word, add `boost × clause_weight` to positive hits. With negation active, add it to negative hits instead. Negative words work the same way in reverse.

Then:

> lexical_score = (positive_hits − negative_hits) / (positive_hits + negative_hits)

If no lexicon word matches, the score is 0.

### 5.3.4 Lexicon Dictionary

The file `backend/data/final_lexical_dictionary_multi.csv` holds **2,171** labelled words:

| Language | Positive | Negative | Total |
|---|---:|---:|---:|
| en | 666 | 545 | 1,211 |
| it | 111 | 127 | 238 |
| de | 103 | 111 | 214 |
| es | 103 | 101 | 204 |
| fr | 69 | 83 | 152 |
| pt | 69 | 82 | 151 |

English words are stemmed when the lexicon loads. Words that appear in both classes are removed from both, so the result is not ambiguous.

### 5.3.5 VADER (English Only)

For English, NLTK `SentimentIntensityAnalyzer` gives `neg`, `neu`, `pos`, and `compound`. VADER is used only for English because it is built for English.

### 5.3.6 Multilingual Model (Non-English)

`model_sentiment.py` wraps `Horizon-Labs/multilingual-sentiment-small`:

- Runs in **ONNX Runtime on CPU** with a quantized model file `onnx/model_quantized.onnx`.
- Creates **4 sessions**, each with 2 threads. Long batches are split across sessions with a thread pool.
- Batch size is 32. Reviews are sorted by length so each batch has less padding.
- Two-pass scoring: reviews with 64 tokens or fewer use a 64-token limit (about 79% of reviews). Longer reviews use the full 128-token limit. Short text gets the same tokens in both passes, so the result is the same, but it is about **1.5× faster**.
- The appended machine translation after `<br>` is cut before scoring. This makes input about **30% shorter**.
- Polarity = `P(positive) − P(negative)`.

Speed improved from about **4 reviews/s** (torch) to about **19 reviews/s** (ONNX quantized, 4 sessions, sorted batches).

### 5.3.7 Hybrid Score Rules

| Language | Lexical part | Second part | Hybrid formula |
|---|---|---|---|
| English (`en`) | English lexicon score | VADER compound | `0.35 × lexical + 0.65 × vader` |
| es, de, it, fr, pt | Language lexicon score | Model polarity | `0.35 × lexical + 0.65 × model_polarity` |
| Other (`other`) | None | Model polarity | `hybrid = model_polarity` |

**Label rule (all languages):**

- `hybrid ≥ 0.05` → **positive**
- `hybrid ≤ −0.05` → **negative**
- else → **neutral**

The weights `HYBRID_LEXICAL_WEIGHT = 0.35` and `HYBRID_VADER_WEIGHT = 0.65` are constants in `sentiment_engine.py` and are reused by the multilingual engine, so the whole project has one definition.

## 5.4 Full Multilingual Build (`rebuild_multilingual.py`)

This script builds the `romelytics_ml` schema from the raw files in one long run:

1. Reset the target tables in `romelytics_ml`.
2. Copy listings and reviews from the old schema, then add listings and reviews that the earlier scorer had deleted.
3. Read raw reviews in chunks of 20,000. Send chunks to a pool of up to 6 worker processes.
4. In each worker: detect language → score → return rows.
5. Save progress after every chunk in a work folder in the temp directory. If the job stops, run the same command again and it continues.
6. Load results with `LOAD DATA LOCAL INFILE`.
7. Add indexes after the load (faster than indexing during insert).
8. Build `listing_sentiment` with `GROUP BY listing_id`, then set `rank_hybrid` with the window function `RANK() OVER (ORDER BY avg_hybrid DESC, listing_id)`.
9. Build `sentiment_monthly` with `DATE_FORMAT(review_date, '%Y-%m')`.

Final data is in the five tables listed in section 4.4.1.

## 5.5 Copy to TiDB Cloud (`scripts/migrate_to_tidb.py`)

The local MySQL runs in Docker. The public app needs a cloud database, so the finished schema is copied to TiDB Cloud.

Key points:

- The copy is **resumable**. The script saves a state file in the temp folder. On restart, it skips finished batches.
- Tables are copied in batches (listings 200 rows, reviews 2,000, review_sentiment 1,000, listing_sentiment 1,000, monthly 500).
- It uses a primary key for upsert (`INSERT ... ON DUPLICATE KEY UPDATE`). The `reviews` table has no primary key, so the target is cleared and the table is recopied in one step.
- Secondary indexes are created on the target **after** the data load.
- It connects with **TLS** (`check_hostname: True`), which TiDB Cloud requires.
- It has reconnect and retry logic. A lost connection does not stop the whole copy; the batch is retried.
- `--check` tests connections and runs preflight checks. `--verify-only` compares row counts. `--yes` runs the copy. `--restart` clears the saved state.

Verification result after the copy:

| Table | Local | TiDB Cloud | Match |
|---|---:|---:|---|
| listings | 37,451 | 37,451 | Yes |
| reviews | 2,622,221 | 2,622,221 | Yes |
| review_sentiment | 2,552,952 | 2,552,952 | Yes |
| listing_sentiment | 32,048 | 32,048 | Yes |
| sentiment_monthly | 197 | 197 | Yes |

## 5.6 Backend API (`backend/app.py`)

### 5.6.1 Configuration (`config.py`)

The config reads database settings in two ways:

1. A full URL: `ROMELYTICS_DB_URL` or `MYSQL_URL`.
2. Single values: `ROMELYTICS_DB_*` or Railway-style `MYSQL*` names.

It trims spaces and stray quotes from values, which is a common problem when settings are copied into a dashboard. TLS turns on automatically when the host ends in `tidbcloud.com`, or when `ROMELYTICS_DB_SSL=true`.

### 5.6.2 Database Connection

SQLAlchemy creates the engine with `mysql+pymysql`, `utf8mb4`, `pool_pre_ping=True`, and `pool_recycle=1800`. `pool_pre_ping` checks a connection before use, so a sleeping cloud database does not cause stale-connection errors.

### 5.6.3 Main Endpoints

**`GET /api/health`** runs `SELECT 1`. Render uses it as the health check.

**`GET /api/meta`** returns neighbourhoods with hotel counts, room types, and global totals (hotels, scored hotels, reviews scored, weighted average hybrid / lexical / VADER, positive / neutral / negative counts). The result is cached for 600 seconds.

**`GET /api/hotels`**

1. Build filters with `build_hotel_filters`: minimum reviews, neighbourhood, room type, superhost, and name search.
2. Get the global prior (`prior_g`) and prior weight (10) from `hotel_prior()`, cached.
3. Build the ranked-score SQL expression with `adj_score_sql()`.
4. Count total rows for pagination.
5. Select the page with `ORDER BY` from a fixed allowed list (`score_desc`, `score_asc`, `reviews_desc`, `name_asc`). Sorting is never built from raw user text.

**`GET /api/hotels/{id}`**

1. Fetch the hotel and its sentiment row. Return 404 if missing.
2. Compute the hotel's ranked score and its rank: count how many listings have a higher ranked score, plus one.
3. Fetch a page of reviews, sorted by `recent` (date), `best` (hybrid high), or `worst` (hybrid low).
4. Return hotel facts, sentiment summary, and reviews.

**`GET /api/review/{review_id}`** fetches the review, then calls `explain_review_v2()` live. The response has three parts: the review values from the database, the hotel name, and the full 9-step explanation.

**`GET /api/photo/{id}`** reads `picture_url` and sends a **302 redirect** to the Airbnb CDN.

> Important design note: the first version downloaded and resized photos on the server and cached them. On the free Render plan (512 MB RAM), many parallel downloads used too much memory and the proxy returned **502** errors. The fix was to redirect the browser to the original image URL. The browser then loads the photo directly and caches it. This removed the memory problem completely and is why most photos now load.

### 5.6.4 In-Memory Cache (`cache.py`)

A small thread-safe cache with a time-to-live of 600 seconds and a maximum of 64 items. It is used for `meta` and `hotel_prior`, which are the same for all users. No Redis is needed.

### 5.6.5 Frontend Serving

If the `frontend` folder exists, `/static` is mounted with `StaticFiles`, and `/` returns `index.html`. The frontend calls the API on the same origin, so there are no CORS problems in production. CORS is open for local testing.

## 5.7 NLP Explanation (the "How the NLP scored this review" panel)

When a user clicks a review, the frontend calls `/api/review/{review_id}`. The backend function `explain_review_v2()` repeats the scoring step by step and returns each intermediate value. The panel shows **9 steps**:

| Step | What it shows |
|---|---|
| 1 | The review text |
| 2 | Tokens (lower case, letters only) and the token count |
| 3 | Stemmed tokens (Porter stemmer for English) or lower-case tokens |
| 4 | Negations found; each one flips the next 4 words |
| 5 | Clauses with weights (0.8 / 1.4) and the lexicon matches in each clause with the weight and "negated" flag |
| 6 | Positive, negative, and neutral words matched |
| 7 | Lexical score formula with real numbers: (pos − neg) / total |
| 8 | VADER positive / neutral / negative / compound bars (English) or model polarity bar (other languages) |
| 9 | Hybrid formula with real numbers and the final label |

This view makes the project easy to demonstrate in a viva. The examiner can see exactly why a review got its score.

## 5.8 Frontend Implementation (`frontend/app.js`, `index.html`, `styles.css`)

The frontend is one JavaScript file with no framework. Main parts:

- **State object:** meta, filters, page, page size, list data, list scroll position, and detail state.
- **`loadMeta()`:** fills the filter dropdowns and summary numbers; shows the database status pill.
- **`loadHotels()`:** builds query parameters, fetches `/api/hotels`, and renders hotel cards. If the requested page is past the last page, it moves to the last page.
- **`renderHotels()`:** builds cards with scores, a distribution bar, and the photo element.
- **`loadHotel()` / `renderDetail()`:** hotel panel and review list with sort and page-size controls.
- **`openExplain()` / `renderExplain()`:** calls `/api/review/{id}` and builds the 9-step panel.
- **`bindEvents()`:** filter changes, debounced search, reset, pagination, hotel open/back, review sort, review page size, and keyboard support (Enter and Space on a review).

Security and usability details:

- `esc()` escapes `& < > " '` in all dynamic text.
- `photoHtml()` uses `loading="lazy"` and an `onerror` handler that removes the broken image and shows a fallback.
- Keys in the frontend use `v=4` cache-busting query strings.

## 5.9 Docker and Deployment

### 5.9.1 Dockerfile

- Base image `python:3.11-slim`.
- Installs `libjpeg` and `libpng` for Pillow.
- Installs Python packages from `requirements.txt`.
- Downloads the NLTK VADER lexicon during the image build.
- Copies `backend/` and `frontend/`.
- Runs Uvicorn on `0.0.0.0` and the port from `$PORT` (default 8000).

`docker-compose.yml` runs the full local stack: MySQL 8.1 (port 3307 on the host) plus the app (port 8000), with health checks and named volumes.

### 5.9.2 Render Setup

`scripts/render_setup.py` automates the Render setup through the Render API:

1. Reads `RENDER_API_KEY` from the private `.env.render` file.
2. Creates or finds the web service (Docker, Singapore, free plan, branch `main`).
3. Adds the database environment variables from `.env.tidb`.
4. Can start a deploy with `--trigger-deploy`.

`render.yaml` documents the same service as a blueprint. Auto-deploy is **off**, so a push to GitHub does not deploy by itself.

### 5.9.3 Environment Variables

| Name | Purpose |
|---|---|
| `ROMELYTICS_DB_HOST` | TiDB Cloud host (`gateway01.ap-southeast-1.prod.aws.tidbcloud.com`) |
| `ROMELYTICS_DB_PORT` | 4000 |
| `ROMELYTICS_DB_USER` | TiDB user |
| `ROMELYTICS_DB_PASSWORD` | TiDB password (secret) |
| `ROMELYTICS_DB_NAME` | `romelytics_ml` |
| `ROMELYTICS_DB_SSL` | `true` |

Secrets are kept out of the repository. `.env.render`, `.env.tidb`, and the other token files are listed in `.gitignore`.

---

# Chapter 6 – Testing

## 6.1 Testing Approach

Testing was done at four levels:

1. **Unit-level checks** of the NLP functions (tokenization, negation, clause weights, hybrid formula) with sample sentences.
2. **Data verification** with `migrate_to_tidb.py --verify-only` to compare source and target row counts.
3. **API checks** with `curl` and the browser against the live URL.
4. **UI checks** in a browser: filters, paging, opening a hotel, opening the review explanation, and photo loading.

## 6.2 Test Cases

| ID | Test | Input / Action | Expected result | Status |
|---|---|---|---|---|
| T1 | Health check | `GET /api/health` | 200 with `{"status":"ok","database":"romelytics_ml"}` | Pass |
| T2 | Meta totals | `GET /api/meta` | 37,451 hotels, 2.55 M scored reviews | Pass |
| T3 | Hotel list default | `GET /api/hotels` | 24 hotels, page 1, sorted by ranked score | Pass |
| T4 | Filter by neighbourhood | `neighbourhood=Trastevere` | Only Trastevere hotels | Pass |
| T5 | Name search with special characters | `q=%` or `q=_` | No SQL error; treated as a literal character | Pass |
| T6 | Invalid sort key | `sort=abc` | Falls back to `score_desc` | Pass |
| T7 | Pagination limit | `page_size=500` | Validation error (max 60) | Pass |
| T8 | Hotel detail | `GET /api/hotels/1` | Hotel facts, scores, rank, review page | Pass |
| T9 | Missing hotel | `GET /api/hotels/999999999` | 404 "Hotel not found" | Pass |
| T10 | Review explain | `GET /api/review/{id}` | 9-step explanation with numbers | Pass |
| T11 | Negation handling | "The room was not clean" | Lexical score negative | Pass |
| T12 | Contrast handling | "Clean but noisy street" | Last clause has more weight | Pass |
| T13 | Apostrophe negation | "I don't recommend it" | `dont` recognised as negation | Pass |
| T14 | Photo redirect | `GET /api/photo/{id}` | 302 to `a0.muscache.com` image URL | Pass |
| T15 | Missing photo | Listing with no `picture_url` | 404 "No photo for this listing" | Pass |
| T16 | Photo display in browser | Open home page | Most visible cards show photos (20 of 24 on the first screen after the fix) | Pass |
| T17 | Frontend search debounce | Type in search box | One API request after typing stops | Pass |
| T18 | Back from hotel detail | Click "All hotels" | Returns to the same scroll position | Pass |
| T19 | Data copy check | `migrate_to_tidb.py --verify-only` | All 5 tables match | Pass |
| T20 | Free server sleep | Open site after 15+ minutes idle | Site wakes and loads within about 1 minute | Pass (slow by design) |

## 6.3 Defects Found and Fixed

| Defect | Cause | Fix |
|---|---|---|
| Photo proxy returned 502 on Render | Server downloaded and resized many photos in parallel; free plan ran out of memory | Changed `/api/photo/{id}` to a 302 redirect to the CDN; added lazy loading on images |
| Render rejected the repository URL | URL ended in `.git`; Render could not fetch it | Removed `.git` from the URL in `render_setup.py` and `render.yaml`; connected the Render GitHub App |
| Nepali / English apostrophe contractions were missed | `don't` split into `don` and `t` | Strip apostrophes inside words before tokenization; extend the negation list |
| Migration stopped on a lost connection | Long batch job with no retry | Added reconnect and retry logic, and a resumable state file |
| Tracked Python cache files in git | `__pycache__/*.pyc` committed | Removed from git index and added to `.gitignore` |

---

# Chapter 7 – Results and Discussion

## 7.1 Data Results

| Item | Value |
|---|---:|
| Listings | 37,451 |
| Raw reviews | 2,622,221 |
| Scored reviews | 2,552,952 |
| Listings with sentiment data | 32,048 |
| Monthly rows | 197 |
| Lexicon words (6 languages) | 2,171 |

The scored review count (2,552,952) is lower than the raw review count (2,622,221) because the rebuild scores only reviews that belong to a listing in the `listings` table. Reviews of listings that are not in that table are left out.

## 7.2 System Results

- The live app returns hotel data from TiDB Cloud on the first request after the free server wakes.
- The photo redirect fixed the image problem: 20 of 24 photos on the first page loaded in a browser test (the rest are lazy-loaded when the user scrolls).
- The model runs at about 19 reviews/s on a normal laptop CPU, which made the full multilingual build practical without a GPU.
- The 9-step explanation panel shows real intermediate numbers for any review, so the score can be checked by hand.
- The ranked score stops a hotel with one good review from taking the top place.

## 7.3 Limitations

1. **Free hosting sleep.** The Render free plan sleeps after about 15 minutes with no visitors. The first load can take up to a minute.
2. **No accuracy benchmark.** The project has no labelled test set of Rome reviews. The scores are checked by reading sample results, not by a precision/recall number. A labelled sample should be added for a formal evaluation.
3. **Model size.** The small multilingual model is fast but less accurate than a large model. Very long reviews are cut at 128 tokens.
4. **Language coverage.** Six languages have their own lexicon. Other languages use the model only.
5. **Static data.** The data is a snapshot. New reviews are not added live.
6. **Sarcasm and mixed feelings.** Like all lexicon-based methods, the lexical score can miss sarcasm. The hybrid score and the model reduce this problem but do not remove it.

---

# Chapter 8 – Conclusion and Future Scope

## 8.1 Conclusion

The project met its objectives. It turned 2.62 million raw reviews into 2.55 million scored review rows, stored them in a cloud database, and made them searchable in a web app. The system handles multiple languages, fixes common English negation problems, uses a fair ranked score, and explains every review score in 9 visible steps. The app is packed in Docker and runs on a public URL with zero hosting cost. The main lessons were:

- A hybrid method (rules + model) gives both speed and good language coverage.
- Sorting batches by length and using ONNX with several sessions gave a large speed gain on CPU.
- Cloud free plans have strict memory limits, so heavy work like image resizing should not run on the server. A redirect was the right fix.
- Long data jobs must be resumable with retries, because network problems will happen.

## 8.2 Future Scope

1. Add a labelled test set of about 500 reviews and report accuracy, precision, and recall for each language.
2. Add a monthly sentiment trend chart to the frontend. The `sentiment_monthly` table already has the data.
3. Add aspect-based sentiment: score *cleanliness*, *location*, *host*, and *value* separately.
4. Add new data automatically with a scheduled job that reads new Inside Airbnb snapshots.
5. Add a larger multilingual model on a GPU for better accuracy.
6. Add caching on the CDN or a small paid Render plan to remove the sleep delay.
7. Add a map view using the latitude and longitude already stored in the `listings` table.
8. Add user accounts and saved lists if the app becomes public.

---

# References

1. Inside Airbnb. *Inside Airbnb: Adding Data to the Debate.* https://insideairbnb.com/get-the-data/
2. Hutto, C. J., and Gilbert, E. "VADER: A Parsimonious Rule-based Model for Sentiment Analysis of Social Media Text." *Proceedings of the Eighth International AAAI Conference on Weblogs and Social Media (ICWSM-14)*, 2014.
3. Bird, S., Klein, E., and Loper, E. *Natural Language Processing with Python.* O'Reilly Media, 2009. (NLTK)
4. Porter, M. F. "An algorithm for suffix stripping." *Program*, 14(3), 1980, pp. 130–137.
5. Horizon Labs. *multilingual-sentiment-small* model card. Hugging Face. https://huggingface.co/Horizon-Labs/multilingual-sentiment-small
6. FastAPI documentation. https://fastapi.tiangolo.com/
7. SQLAlchemy documentation. https://docs.sqlalchemy.org/
8. ONNX Runtime documentation. https://onnxruntime.ai/docs/
9. TiDB Cloud documentation. https://docs.pingcap.com/tidbcloud/
10. Render documentation. https://render.com/docs
11. Nakatani, M. *langdetect* Python library. https://pypi.org/project/langdetect/
12. Docker documentation. https://docs.docker.com/

---

# Appendix

## Appendix A – Project File Map

| File | Role |
|---|---|
| `backend/app.py` | FastAPI app and all endpoints |
| `backend/config.py` | Environment and database settings |
| `backend/cache.py` | In-memory TTL cache |
| `backend/sentiment_engine.py` | English lexicon engine, VADER, constants, label rule |
| `backend/sentiment_engine_v2.py` | Multilingual hybrid engine and 9-step explanation |
| `backend/model_sentiment.py` | ONNX multilingual model wrapper |
| `backend/language_detect.py` | Language detection for reviews |
| `backend/score_sentiment.py` | First (English-only) batch scoring script |
| `backend/setup_db.py` | Create database and load listings and reviews |
| `backend/enrich_details.py` | Add photos, descriptions, URLs from full listings file |
| `backend/rebuild_multilingual.py` | Full multilingual scoring build into `romelytics_ml` |
| `backend/data/final_lexical_dictionary_multi.csv` | Lexicon for 6 languages |
| `backend/data/final_lexical_dictionary.csv` | English-only lexicon |
| `frontend/index.html` | Page structure |
| `frontend/app.js` | All frontend logic |
| `frontend/styles.css` | Styling |
| `scripts/migrate_to_tidb.py` | Resumable copy from local MySQL to TiDB Cloud |
| `scripts/render_setup.py` | Create Render service and set environment variables |
| `render.yaml` | Render blueprint |
| `Dockerfile` | App container |
| `docker-compose.yml` | Local MySQL + app stack |

## Appendix B – Environment Variables

| Variable | Default | Note |
|---|---|---|
| `ROMELYTICS_DB_URL` | – | Full MySQL URL; takes priority |
| `ROMELYTICS_DB_HOST` | `127.0.0.1` | Also reads `MYSQLHOST` |
| `ROMELYTICS_DB_PORT` | `3306` | Also reads `MYSQLPORT` |
| `ROMELYTICS_DB_USER` | `root` | Also reads `MYSQLUSER` |
| `ROMELYTICS_DB_PASSWORD` | `YourNewPassword` (local dev only) | Also reads `MYSQLPASSWORD` |
| `ROMELYTICS_DB_NAME` | `romelytics` | Production uses `romelytics_ml` |
| `ROMELYTICS_DB_SSL` | auto for `tidbcloud.com` | Set `true` on TiDB Cloud |
| `ML_DB_NAME` | `romelytics_ml` | Target schema for the rebuild script |
| `ML_CHUNK_ROWS` | `20000` | Rows per chunk in the rebuild |
| `ML_MODEL_FAST_LEN` | `64` | Fast-pass token limit |
| `ML_MODEL_MAX_LEN` | `128` | Maximum token limit |
| `ML_MODEL_SESSIONS` | `4` | ONNX sessions |
| `ML_MODEL_THREADS` | `2` | Threads per session |

## Appendix C – Sample API Response (`GET /api/hotels?page_size=1`)

```json
{
  "total": 37451,
  "page": 1,
  "page_size": 1,
  "pages": 37451,
  "sort": "score_desc",
  "hotels": [
    {
      "id": "123456",
      "name": "Example apartment",
      "neighbourhood": "Trastevere",
      "room_type": "Entire home/apt",
      "rating": 4.92,
      "review_count": 120,
      "avg_hybrid": 0.8123,
      "avg_lexical": 0.6400,
      "avg_vader": 0.9048,
      "positive": 116,
      "neutral": 3,
      "negative": 1,
      "pos_share": 0.9667,
      "neg_share": 0.0083,
      "rank": 15,
      "ranked_score": 0.7850
    }
  ]
}
```

*(Values above are illustrative.)*

## Appendix D – Sample Explanation Output (shortened)

For the review **"The apartment was clean but the street was very noisy."** (English):

1. Tokens: `the apartment was clean but the street was very noisy`
2. Stems: `the apart wa clean but the street wa veri noisi`
3. Negations: none
4. Clauses: Clause 1 "The apartment was clean" (weight 0.8); Clause 2 "the street was very noisy" (weight 1.4)
5. Matches: `clean` positive (×0.8); `noisi` negative (×1.3 × 1.4 = 1.82)
6. Lexical score: (0.8 − 1.82) / 2.62 ≈ **−0.39** (illustrative)
7. VADER compound: negative (illustrative)
8. Hybrid: 0.35 × lexical + 0.65 × compound
9. The final label follows the −0.05 / +0.05 thresholds.

## Appendix E – How to Run the Project

```bash
# Local run
pip install -r requirements.txt
python -m nltk.downloader vader_lexicon
cd backend
uvicorn app:app --reload

# Full local stack with MySQL
docker compose up -d

# Copy data to TiDB Cloud
python scripts/migrate_to_tidb.py --check
python scripts/migrate_to_tidb.py --yes
python scripts/migrate_to_tidb.py --verify-only
```

**Live app:** https://romelytics.onrender.com

---

*End of Report*

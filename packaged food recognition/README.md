# Packed Food Nutrition Recognition & Consumption Tracker

A multimodal nutrition tracker: the user photographs the nutrition label of a packaged food item, a vision-language model (VLM) extracts the nutrient values into structured JSON, and the user describes how much they consumed ("I ate 3 biscuits", "half the bottle") in natural language. The system converts that description into a precise amount and calculates the consumed nutrients — with deterministic math, never AI-guessed numbers.

## How it works

```
User takes/upload
  photo of nutrition label
            |
            v
    Image quality validation        (corrupt / too small / too dark / too blurry)
            |
            v
    Vision model extraction         (Qwen-VL via vLLM, OpenAI-compatible API)
            |
            v
    Readable? ---- NO ---- retry message: "please take a clearer photo"
            |
           YES
            v
    Structured nutrition JSON       (serving size, basis, calories, macros, ...)
            |
            v
    User: "I ate 3 biscuits" / "half bottle" / "250 ml"
            |
            v
    Consumption parser (LLM)        ->  {quantity: 3, unit: "biscuit", kind: "piece"}
            |
            v
    Deterministic calculation       (pure Python, no AI math)
            |
            v
    Consumed nutrients + steps shown to user
```

The project is deliberately split into **four independent components** so each can be tested and debugged on its own:

| Component | File | Responsibility |
|---|---|---|
| Image validation | `backend/services/image_quality.py` | Rejects corrupt, tiny, dark, or blurry images before any AI call |
| Vision extraction | `backend/services/vision_service.py` | Sends the photo to the VLM, asks for STRICT JSON, decides `retry_required` |
| Consumption parsing | `backend/services/consumption_parser.py` | LLM turns "half the bottle" or "2 bites each ~3 g" into `{fraction: 0.5, kind: "container"}` |
| Nutrient calculation | `backend/services/nutrient_calculator.py` | Exact math converting consumption to label basis — no AI involved |

**Most important safety rule** (embedded in the vision system prompt): *never infer or guess nutrition values that are unreadable*. Any blurred/obscured/uncertain value must be returned as `null` and listed in `missing_fields`. The system asks for another photo instead of guessing.

## Tech stack

- **Backend:** FastAPI + Uvicorn
- **Frontend:** Streamlit (`st.camera_input` + `st.file_uploader`)
- **Vision/Language model:** Qwen-VL (or any OpenAI-compatible chat-completions VLM) served by vLLM
- **Image checks:** Pillow + OpenCV (Laplacian variance for blur, mean brightness)
- **Validation/Config:** Pydantic v2, pydantic-settings

## Project structure

```
packaged food recognition/
├── backend/
│   ├── main.py                  # FastAPI app, CORS, logging, /health
│   ├── config.py                # pydantic-settings, validated .env config
│   ├── routes/
│   │   └── nutrition.py         # POST /api/analyze-label, POST /api/calculate
│   ├── models/
│   │   └── schemas.py           # Pydantic request/response schemas
│   └── services/
│       ├── llm.py               # OpenAI-compatible client, retries, VLMError
│       ├── image_quality.py     # pre-AI image checks
│       ├── vision_service.py    # label extraction + retry decision logic
│       ├── consumption_parser.py# "3 biscuits" -> structured consumption
│       └── nutrient_calculator.py # deterministic math + follow-up questions
├── frontend/
│   └── app.py                   # Streamlit UI (5-step flow)
├── tests/
│   ├── test_calculator.py       # calculation engine tests
│   └── test_vision_service.py   # message/translation logic tests
├── .streamlit/config.toml
├── .env / .env.example          # configuration
├── requirements.txt             # runtime dependencies
├── requirements-dev.txt         # test dependencies
└── pytest.ini
```

## Prerequisites

- Python 3.10+ (developed on 3.13)
- A running VLM server that speaks the OpenAI chat-completions API — typically **vLLM** serving a vision model such as `Qwen3-VL`. The server must accept `data:image/jpeg;base64,...` image URLs in message content (vLLM's default OpenAI-compatible endpoint does).

## Setup

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # Linux/macOS

# 2. Install dependencies
pip install -r requirements.txt
pip install -r requirements-dev.txt   # only needed for running tests

# 3. Configure the environment
copy .env.example .env            # Windows
# cp .env.example .env            # Linux/macOS

# 4. Edit .env to point at your vLLM server
```

### Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `VLM_BASE_URL` | `http://localhost:8222/v1` | Your vLLM OpenAI-compatible endpoint (must end in `/v1`) |
| `VLM_MODEL_NAME` | *(required)* | Model id served by vLLM (e.g. `/home/server/Documents/llms/qwen3.5_9bvl_awq`) |
| `VLM_API_KEY` | `EMPTY` | API key; vLLM usually accepts any value |
| `VLM_TIMEOUT` | `180` | Per-request timeout in seconds |
| `MIN_CONFIDENCE` | `0.6` | Below this model confidence, the image is rejected for retake |
| `MIN_IMAGE_DIMENSION` | `160` | Minimum pixel dimension for accepted images |
| `MIN_BRIGHTNESS` | `20` | Mean brightness (0–255) below which the image is "too dark" |
| `MIN_BLUR_SCORE` | `60` | Laplacian variance below which the image is "too blurry" |
| `MAX_UPLOAD_MB` | `10` | Maximum accepted image size |
| `ALLOWED_ORIGINS` | `http://localhost:8501` | Comma-separated CORS origins |
| `LOG_LEVEL` | `INFO` | Backend log level |

The backend fails fast at startup if `VLM_MODEL_NAME` is missing or `VLM_BASE_URL` is not a valid HTTP URL.

## Running

**Backend** (port 8001 — port 8000 is commonly occupied on Windows):

```bash
uvicorn backend.main:app --reload --port 8001
```

**Frontend** (separate terminal):

```bash
streamlit run frontend/app.py
```

- Streamlit UI: `http://localhost:8501`
- API docs (Swagger): `http://localhost:8001/docs`
- Health check: `http://localhost:8001/health`

> If the backend runs on a different host/port, set `NUTRITION_API_URL` in the environment before starting Streamlit:
> `set NUTRITION_API_URL=http://192.168.x.x:8001`

## API reference

### `GET /health`

```
200 {"status": "ok", "version": "1.0.0", "vlm_base_url": "...", "vlm_model": "..."}
```

### `POST /api/analyze-label`

Multipart form upload, field name `image` (JPG/PNG/WEBP, max 10 MB).

**Success (200):**

```json
{
  "status": "success",
  "retry_required": false,
  "message": "Nutrition information recognized.",
  "missing_fields": [],
  "product": {"name": "Cadbury Bournville", "net_quantity": 78.0, "net_quantity_unit": "g"},
  "nutrition": {
    "product_name": "Cadbury Bournville",
    "net_quantity": 78.0,
    "net_quantity_unit": "g",
    "basis": "per_100g",
    "serving_size": 20.0,
    "serving_unit": "g",
    "pieces_per_serving": null,
    "energy_kcal": 526.0,
    "energy_kj": 2201.0,
    "protein_g": 6.1,
    "carbohydrate_g": 58.0,
    "sugar_g": 45.7,
    "added_sugar_g": 40.0,
    "sugar_alcohol_g": null,
    "fat_g": 31.6,
    "saturated_fat_g": 19.0,
    "trans_fat_g": null,
    "monounsaturated_fat_g": null,
    "polyunsaturated_fat_g": null,
    "fiber_g": 3.2,
    "cholesterol_mg": 8.0,
    "sodium_mg": 13.6,
    "potassium_mg": 300.0,
    "calcium_mg": 60.0,
    "iron_mg": 2.4,
    "vitamin_a_mcg": null,
    "vitamin_c_mg": null,
    "vitamin_d_mcg": 1.1,
    "additional_nutrients": [
      {"name": "vitamin b12", "value": 2.5, "unit": "mcg"},
      {"name": "zinc", "value": 8.0, "unit": "mg"}
    ],
    "confidence": 0.95
  }
}
```

`nutrition.basis` is the critical field — the label may report values **per serving**, **per 100 g**, **per 100 ml**, **per piece**, or **per package**. The calculation engine needs to know which.

`nutrition.additional_nutrients` is **dynamic**: any nutrient printed on the label that is not one of the fixed fields above (e.g. vitamin B12, zinc, magnesium, selenium, niacin, folate) is captured here with its printed unit (`g`, `mg`, `mcg`, `IU`, `%`, ...). Nothing printed on the label is dropped.

**Retry (200, user must take another photo):**

```json
{
  "status": "retry",
  "retry_required": true,
  "message": "The nutrition information in this photo is not clear enough to read. Please retake the photo closer to the nutrition table, with good lighting and no glare.",
  "missing_fields": []
}
```

Different retry reasons produce user-friendly messages:
- *Front of package / no nutrition table* → "This photo doesn't show a nutrition table..."
- *Blurry/dark/cropped table* → "The nutrition information ... is not clear enough to read..."
- *Table visible but key fields unreadable* → lists up to 5 missing fields, e.g. "serving size, calories..."
- *Label too small in frame* → adds "move closer and fill the frame with the table"
- *Low model confidence* → "I couldn't read this label reliably..."

### `POST /api/calculate`

```json
{
  "nutrition": { "...same structure as analyze-label success..." },
  "consumption_text": "I ate 3 biscuits"
}
```

**Success (200):**

```json
{
  "status": "ok",
  "interpreted_consumption": {"raw_text": "I ate 3 biscuits", "quantity": 3, "unit": "biscuit", "fraction": null, "kind": "piece", "grams_per_unit": null, "package_quantity": null, "package_unit": null, "note": null},
  "resolution": {
    "status": "ok",
    "multiplier": 1.5,
    "servings_consumed": 1.5,
    "consumed_amount": 3,
    "consumed_amount_unit": "piece",
    "steps": [
      "Nutrition values are reported per serving.",
      "Serving size: 20 g (2 pieces).",
      "You consumed 3 pieces.",
      "3 pieces = 1.5 servings."
    ]
  },
  "consumed_nutrients": {"energy_kcal": 142.5, "protein_g": 2.25, "carbohydrate_g": 19.8, "sugar_g": 7.65, "fat_g": 6.3, "cholesterol_mg": 1.2, "sodium_mg": 105},
  "consumed_additional_nutrients": [{"name": "vitamin b12", "value": 0.04, "unit": "mcg"}]
}
```

`consumed_additional_nutrients` lists the same per-consumption-scaled values as `consumed_nutrients`, but for the dynamically captured nutrients. Both are computed with the identical multiplier, so the math stays deterministic for every value on the label.

**Needs more information (200):** the system never guesses a conversion it cannot compute:

```json
{
  "status": "need_information",
  "message": "The label gives nutrition per serving, but I can't tell how many pieces make one serving. Do you know how many pieces are in one serving?",
  "resolution": {"status": "need_information", "question": "..."}
}
```

**Error (200):** unparseable consumption text, unreachable model server, etc.

### Supported consumption phrases

The consumption parser is **intent-based, not hardcoded**. The model reads the user's sentence and classifies it into one of six generic kinds, carrying the user's own unit word along with it:

| Kind | Meaning | Examples | Parsed as |
|---|---|---|---|
| `piece` | Counted items | "3 biscuits", "2 cookies", "half a biscuit" | `{quantity: 3, unit: "biscuit", kind: "piece"}` |
| `weight` | Mass | "50 g", "0.1 kg", "30 grams" (kg→g auto) | `{quantity: 50, unit: "g", kind: "weight"}` |
| `volume` | Liquid | "250 ml", "0.5 l" (l→ml auto) | `{quantity: 250, unit: "ml", kind: "volume"}` |
| `serving` | Servings/portions | "2 servings", "half a serving" | `{quantity: 2, unit: "serving", kind: "serving"}` |
| `container` | Fraction/count of the whole package | "half the chocolate", "quarter of the packet", "whole bottle", "full pack" | `{fraction: 0.5, unit: "chocolate", kind: "container"}` |
| `other` | Anything not convertible from a label | "2 bites", "one scoop", "a handful", "1 glass" | `{quantity: 2, unit: "bite", kind: "other"}` |

The parser **never refuses** on an unknown unit — unknown words are returned as-is and classified `other`, where the calculator asks a friendly clarifying question instead of guessing. `half the chocolate` works because the model understands the chocolate is the package (container), while `half a biscuit` is a piece of a biscuit (`piece`).

If the model returns no `kind`, the calculator falls back to classifying the unit itself (piece/weight/volume/serving/container/other), so the API stays robust even for manually constructed requests.

### Package size from the sentence or the UI

When the label photo does not show the package weight/volume (very common), the user's own words or a simple input field provide it:

- **In the sentence:** "i drank half of the total 250 ml bottle" → the parser captures `package_quantity: 250, package_unit: "ml"` and the calculator uses it directly:
  `0.5 × 250 ml = 125 ml` → `125 / 100 × 39 kcal = 48.8 kcal`
- **In the UI:** the confirmation screen always shows editable **Package net quantity** and **Serving size** inputs (with g/ml/kg/l/pieces unit dropdowns), pre-filled with whatever the vision model read. If a value is missing or wrong, the user corrects it there before continuing — the corrected values are sent with the calculation request.

| User says | Parsed as | Calculated |
|---|---|---|
| "i drank half of the total 250 ml bottle" | `{fraction: 0.5, unit: "bottle", kind: "container", package_quantity: 250, package_unit: "ml"}` | 0.5 × 250 = **125 ml** → 125/100 × label |
| "half the 120 g packet" | `{fraction: 0.5, unit: "packet", kind: "container", package_quantity: 120, package_unit: "g"}` | 0.5 × 120 = **60 g** → 60/100 × label |

If neither the label nor the sentence provides the package size, the friendly clarification question is still asked.

### Fixed schema + dynamic nutrients

The nutrition schema uses a **hybrid approach**:

- **Fixed, validated core fields** — the 21 nutrients the calculator understands with confidence (calories, macros, sugars, fats, fiber, cholesterol, sodium, potassium, calcium, iron, vitamins A/C/D). Each has a known unit (`kcal`, `g`, `mg`, `mcg`), so scaling by the consumption multiplier is always correct.
- **Dynamic `additional_nutrients`** — the vision model also reports **any other nutrient it sees** on the label (vitamin B12, zinc, magnesium, selenium, niacin, folate, vitamin E/K, ...) as `{name, value, unit}`, without a fixed limit. The calculator scales those with the same multiplier and returns them as `consumed_additional_nutrients`. Common unit spellings (`grams`, `µg`, `milligrams`, ...) are normalized to `g`/`mcg`/`mg`.

Why not a fully dynamic schema? The calculator multiplies every value by the amount consumed, so it must *know* each value's unit — "526" is meaningless unless we know it is kcal. A validated core schema guarantees that, while the dynamic list guarantees we never drop a nutrient just because we didn't enumerate it.

Field names are single-sourced in `backend/models/schemas.py` (`NUTRIENT_FIELDS`); the vision prompt, extraction dict, and calculator are generated from it, so the three can never drift apart.

### Per-unit weight hints

When the user supplies a per-unit weight, the parser captures it as `grams_per_unit` and the calculator converts it to total grams automatically — no follow-up question needed:

| User says | Parsed as | Calculated |
|---|---|---|
| "2 bites, each bite about 3 grams" | `{quantity: 2, unit: "bite", kind: "other", grams_per_unit: 3}` | 2 × 3 = **6 g** → 6/100 × label |
| "3 biscuits, each around 5 g" | `{quantity: 3, unit: "biscuit", kind: "piece", grams_per_unit: 5}` | 3 × 5 = **15 g** → 15/100 × label |

The calculation steps show the conversion, e.g. "At ~3 g each, 2 bites = 6 g." If the user gives no weight hint, ambiguous units (`other`) still trigger the friendly clarification question.

### How calculation works (examples)

**3 biscuits, label per serving (2 biscuits = 20 g, 95 kcal):**
`multiplier = 3 / 2 = 1.5 servings` → `95 × 1.5 = 142.5 kcal`

**Half bottle, label per 100 ml (bottle 500 ml, 40 kcal/100 ml):**
`consumed = 500 × 0.5 = 250 ml` → `multiplier = 250 / 100 = 2.5` → `40 × 2.5 = 100 kcal`

**Half packet, label per 100 g (packet 80 g, 450 kcal/100 g):**
`consumed = 80 × 0.5 = 40 g` → `multiplier = 40 / 100 = 0.4` → `450 × 0.4 = 180 kcal`

Missing package weight, missing serving size, missing pieces-per-serving, or ambiguous units ("a cup") all trigger a single specific follow-up question — never a made-up conversion.

## User flow in the UI

1. **Take/upload photo** — camera or file upload
2. **Analyze** — on failure, shows a friendly retake message; on success shows the extracted label
3. **Confirm** — "I found this on the label: ... Looks correct?"
4. **Consumption** — "I ate 3 biscuits"
5. **Result** — calories metric, protein/carbs/fat, calculation steps, "Log this entry" (session-only diary in the sidebar)

All state lives in `st.session_state`; "Start Over" resets the flow. Entries are kept for the Streamlit session only — persistence (e.g. SQLite/PostgreSQL) is an easy next step.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -v
```

The suite covers:
- Calculation scenarios: pieces, fractions, grams, ml, per-piece labels, kg/l conversion, per-unit weight hints, package size from the sentence
- "Ask, don't guess" cases (missing serving size, pieces, package volume, ambiguous units)
- Expanded core nutrients (added sugars, trans fat, cholesterol, vitamins) and dynamic `additional_nutrients` scaling
- Friendly message mapping and field translation, negative-value clamping, unit normalization

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Could not reach the backend at http://localhost:8001` | Start the backend first: `uvicorn backend.main:app --port 8001` |
| `[Errno 13]` when binding port 8000 | Port occupied by another process (common on Windows). Use `--port 8001`. |
| `The AI model server could not be reached` | vLLM down, or `VLM_BASE_URL`/`VLM_API_KEY` wrong in `.env` |
| Model returns rambling text instead of JSON | Qwen3 thinking mode must be disabled. This code sends `extra_body={"chat_template_kwargs": {"enable_thinking": False}}` automatically. |
| Every photo says "not clear enough" | Lower `MIN_BLUR_SCORE` / `MIN_CONFIDENCE` slightly, or take closer photos |
| Streamlit camera permission denied | Browser must be granted camera access (address-bar prompt); on Windows check Windows privacy settings |
| CORS error in browser console | `ALLOWED_ORIGINS` must include the exact Streamlit origin (`http://localhost:8501`) |

## Extending

- **Swap the VLM:** everything goes through `backend/services/llm.py` — point `VLM_BASE_URL`/`VLM_MODEL_NAME` at any OpenAI-compatible endpoint (Ollama, Groq, Azure, another vLLM).
- **OCR fallback:** for extra reliability, combine a dedicated OCR pass with vision extraction before finalizing values.
- **Persistence:** replace the session-only log with SQLite/PostgreSQL (`users`, `products`, `nutrition_labels`, `consumption_logs`).
- **Deployment:** run Uvicorn behind a reverse proxy (Nginx/Caddy) with `--workers N`; Streamlit can be served on the same domain via a subpath.
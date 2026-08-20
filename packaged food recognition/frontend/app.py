import hashlib
import os

import requests
import streamlit as st

API_URL = os.getenv("NUTRITION_API_URL", "http://localhost:8001")
REQUEST_TIMEOUT = int(os.getenv("NUTRITION_REQUEST_TIMEOUT", "300"))

_BLUR_CSS = """
<style>
div[data-testid="stVerticalBlockBorderWrapper"]:has(div.pending-blur-marker) {
    filter: blur(6px);
    opacity: 0.6;
    pointer-events: none;
    user-select: none;
}
</style>
"""

NUTRIENT_DISPLAY = {
    "energy_kcal": ("Calories", "kcal"),
    "energy_kj": ("Energy (kJ)", "kJ"),
    "protein_g": ("Protein", "g"),
    "carbohydrate_g": ("Carbohydrates", "g"),
    "sugar_g": ("Sugar", "g"),
    "added_sugar_g": ("Added Sugar", "g"),
    "sugar_alcohol_g": ("Sugar Alcohols", "g"),
    "fat_g": ("Fat", "g"),
    "saturated_fat_g": ("Saturated Fat", "g"),
    "trans_fat_g": ("Trans Fat", "g"),
    "monounsaturated_fat_g": ("Monounsaturated Fat", "g"),
    "polyunsaturated_fat_g": ("Polyunsaturated Fat", "g"),
    "fiber_g": ("Fiber", "g"),
    "cholesterol_mg": ("Cholesterol", "mg"),
    "sodium_mg": ("Sodium", "mg"),
    "potassium_mg": ("Potassium", "mg"),
    "calcium_mg": ("Calcium", "mg"),
    "iron_mg": ("Iron", "mg"),
    "vitamin_a_mcg": ("Vitamin A", "mcg"),
    "vitamin_c_mg": ("Vitamin C", "mg"),
    "vitamin_d_mcg": ("Vitamin D", "mcg"),
}

st.set_page_config(page_title="Packed Food Nutrition Tracker", page_icon="\U0001F966")

st.html(_BLUR_CSS)

if "nutrition" not in st.session_state:
    st.session_state.nutrition = None
if "product" not in st.session_state:
    st.session_state.product = None
if "confirmed" not in st.session_state:
    st.session_state.confirmed = False
if "result" not in st.session_state:
    st.session_state.result = None
if "log" not in st.session_state:
    st.session_state.log = []
if "analyzed_image_key" not in st.session_state:
    st.session_state.analyzed_image_key = None


def _image_key(image) -> str | None:
    if image is None:
        return None
    return hashlib.sha256(image.getvalue()).hexdigest()
if "analyzed_image_key" not in st.session_state:
    st.session_state.analyzed_image_key = None


def _image_key(image) -> str | None:
    if image is None:
        return None
    return hashlib.sha256(image.getvalue()).hexdigest()

st.title("Packed Food Nutrition Tracker")

st.write(
    "Take a clear, close photo of the **nutrition label** on the package "
    "(with good lighting, no glare), or upload an existing photo."
)

st.sidebar.header("Today's Log")
if st.session_state.log:
    total_kcal = sum(
        entry.get("calories_kcal", 0) for entry in st.session_state.log
    )
    st.sidebar.metric("Total calories consumed", f"{total_kcal:.0f} kcal")
    for entry in st.session_state.log:
        with st.sidebar.expander(entry["title"]):
            st.code(entry["text"], language=None)
else:
    st.sidebar.write("No entries yet.")

with st.sidebar:
    if st.button("Start Over", use_container_width=True):
        for key in ("nutrition", "product", "confirmed", "result"):
            st.session_state[key] = None if key != "confirmed" else False
        st.session_state.analyzed_image_key = None
        st.rerun()


def _show_request_error(exc: Exception) -> None:
    if isinstance(exc, requests.exceptions.ConnectionError):
        st.error(
            f"Could not reach the backend at {API_URL}. "
            "Is it running? Start it with:\n\n"
            "`uvicorn backend.main:app --reload --port 8001`"
        )
    elif isinstance(exc, requests.exceptions.Timeout):
        st.error(
            "The AI model took too long to respond. "
            "Please try again - if this keeps happening, check the model server."
        )
    elif isinstance(exc, requests.exceptions.HTTPError):
        try:
            detail = exc.response.json().get("message")
            st.error(detail or f"The backend returned an error ({exc.response.status_code}).")
        except Exception:
            st.error(f"The backend returned an error ({exc.response.status_code}).")
    else:
        st.error(f"Something went wrong: {exc}")


def _post_files(path: str, files: dict):
    return requests.post(
        f"{API_URL}{path}", files=files, timeout=REQUEST_TIMEOUT
    )


def _post_json(path: str, payload: dict):
    return requests.post(
        f"{API_URL}{path}", json=payload, timeout=REQUEST_TIMEOUT
    )


# ---------------- STEP 1: image ----------------
picture = st.camera_input("Take a picture of the nutrition label")
uploaded = st.file_uploader(
    "Or upload a nutrition-label image", type=["jpg", "jpeg", "png", "webp"]
)

image = picture or uploaded

if image is not None:
    st.image(image, caption="Your image", width=400)

    if st.button("Analyze Nutrition Label", type="primary"):
        st.session_state.nutrition = None
        st.session_state.product = None
        st.session_state.confirmed = False
        st.session_state.result = None
        with st.spinner("Reading the nutrition label..."):
            try:
                response = _post_files(
                    "/api/analyze-label",
                    {"image": (image.name, image.getvalue(), image.type)},
                )
                response.raise_for_status()
                result = response.json()
            except Exception as exc:
                _show_request_error(exc)
                result = None

        if result is not None:
            if result["retry_required"]:
                st.error(result["message"])
            else:
                st.session_state.nutrition = result["nutrition"]
                st.session_state.product = result["product"]
                st.session_state.analyzed_image_key = _image_key(image)
                st.success("Nutrition information recognized.")

# ---------------- STEP 2-4: previous details ----------------
# While a new image is picked but not yet analyzed, the details below are
# blurred and non-interactive (the sidebar log is untouched).
pending_new_image = (
    image is not None
    and _image_key(image) != st.session_state.analyzed_image_key
)

if st.session_state.nutrition is not None:
    if pending_new_image:
        st.warning(
            "New image selected \u2014 click **Analyze Nutrition Label** above "
            "to replace the details below."
        )
    with st.container(border=True):
        if pending_new_image:
            st.html('<div class="pending-blur-marker" style="display:none"></div>')

        nutrition = st.session_state.nutrition
        product = st.session_state.product or {}

        st.subheader("Here's what we read from the label")

        name = product.get("name") or nutrition.get("product_name") or "Unknown product"
        st.write(f"**Product:** {name}")

        basis_map = {
            "per_serving": "per serving",
            "per_100g": "per 100 g",
            "per_100ml": "per 100 ml",
            "per_piece": "per piece",
            "per_package": "per package",
        }
        basis = basis_map.get(nutrition.get("basis"), nutrition.get("basis"))

        serving_line = "not found"
        if nutrition.get("serving_size") is not None:
            serving_line = (
                f"{nutrition['serving_size']:g} {nutrition.get('serving_unit') or ''}".strip()
            )
            if nutrition.get("pieces_per_serving") is not None:
                serving_line += (
                    f" ({nutrition['pieces_per_serving']:g} pieces)"
                )

        st.write(
            f"**Serving size:** {serving_line}  \n"
            f"**Nutrition values:** {basis}  \n"
            f"**Net quantity:** "
            f"{nutrition.get('net_quantity') or 'not found'}"
            f" {nutrition.get('net_quantity_unit') or ''}"
        )

        label_lines = []
        max_label = max(len(d) for d, _ in NUTRIENT_DISPLAY.items())
        for field, (display, unit) in NUTRIENT_DISPLAY.items():
            value = nutrition.get(field)
            if value is not None:
                label_lines.append(f"{display:<{max_label}} : {value:>8.2f} {unit}")
        for extra in nutrition.get("additional_nutrients") or []:
            label_lines.append(
                f"{extra['name'].title():<{max_label}} : {extra['value']:>8.2f} {extra['unit']}"
            )

        st.code("\n".join(label_lines) or "No nutrients recognized")

        st.divider()
        st.caption(
            "We couldn't read the package weight/volume or serving size from "
            "the label, or the value looks wrong? Enter it below and we'll use "
            "it for the calculations."
        )
        units_list = ["g", "ml", "kg", "l", "pieces"]
        cur_pkg_unit = (nutrition.get("net_quantity_unit") or "g").lower()
        cur_serve_unit = (nutrition.get("serving_unit") or "g").lower()

        with st.form("corrections"):
            col1, col2 = st.columns(2)
            pkg_value = col1.number_input(
                "Package net quantity",
                value=float(nutrition.get("net_quantity") or 0.0),
                min_value=0.0,
                step=1.0,
            )
            pkg_unit = col2.selectbox(
                "Package unit",
                units_list,
                index=units_list.index(cur_pkg_unit)
                if cur_pkg_unit in units_list
                else 0,
            )
            col3, col4 = st.columns(2)
            serve_value = col3.number_input(
                "Serving size",
                value=float(nutrition.get("serving_size") or 0.0),
                min_value=0.0,
                step=1.0,
            )
            serve_unit = col4.selectbox(
                "Serving unit",
                units_list,
                index=units_list.index(cur_serve_unit)
                if cur_serve_unit in units_list
                else 0,
            )

            if st.form_submit_button("Looks correct \u2014 continue", type="primary"):
                if pkg_value > 0:
                    nutrition["net_quantity"] = pkg_value
                    nutrition["net_quantity_unit"] = pkg_unit
                if serve_value > 0:
                    nutrition["serving_size"] = serve_value
                    nutrition["serving_unit"] = serve_unit
                st.session_state.nutrition = nutrition
                st.session_state.confirmed = True
                st.rerun()

        # ---------------- STEP 3: consumption amount ----------------
        if st.session_state.confirmed:
            st.divider()
            st.subheader("How much did you consume?")
            consumed_text = st.text_input(
                "Describe your consumption",
                placeholder="e.g. I ate 3 biscuits / I drank half the bottle / I ate half the packet / 250 ml",
            )

            if st.button("Calculate Consumed Nutrients", type="primary"):
                if not consumed_text.strip():
                    st.warning("Please describe how much you consumed.")
                else:
                    with st.spinner("Interpreting your consumption..."):
                        try:
                            response = _post_json(
                                "/api/calculate",
                                {
                                    "nutrition": st.session_state.nutrition,
                                    "consumption_text": consumed_text,
                                },
                            )
                            response.raise_for_status()
                            result = response.json()
                        except Exception as exc:
                            _show_request_error(exc)
                            result = None

                    if result is not None:
                        if result["status"] == "need_information":
                            st.warning(result["message"])
                        elif result["status"] == "error":
                            st.error(result["message"])
                        else:
                            st.session_state.result = result
                            st.rerun()

        # ---------------- STEP 4: result ----------------
        if st.session_state.confirmed and st.session_state.result is not None:
            result = st.session_state.result
            nutrients = result["consumed_nutrients"]
            resolution = result["resolution"] or {}
            interpreted = result["interpreted_consumption"] or {}

            st.divider()
            st.subheader("Nutrients Consumed")

            st.metric("Calories", f"{nutrients.get('energy_kcal', 0):.1f} kcal")
            col1, col2, col3 = st.columns(3)
            col1.metric("Protein", f"{nutrients.get('protein_g', 0):.2f} g")
            col2.metric("Carbohydrates", f"{nutrients.get('carbohydrate_g', 0):.2f} g")
            col3.metric("Fat", f"{nutrients.get('fat_g', 0):.2f} g")

            st.write("---")
            st.write("**How this was calculated**")
            for step in resolution.get("steps", []):
                st.write(f"- {step}")

            with st.expander("Full nutrient breakdown"):
                lines = []
                max_label = max(len(d) for d, _ in NUTRIENT_DISPLAY.items())
                for field, (label, unit) in NUTRIENT_DISPLAY.items():
                    if field in nutrients:
                        lines.append(f"{label:<{max_label}} : {nutrients[field]:>8.2f} {unit}")
                for extra in result.get("consumed_additional_nutrients") or []:
                    lines.append(f"{extra['name'].title():<{max_label}} : {extra['value']:>8.2f} {extra['unit']}")
                st.code("\n".join(lines))

            if st.button("Log this entry", type="primary"):
                raw = interpreted.get("raw_text", "")
                energy_kcal = nutrients.get("energy_kcal", 0)
                entry_lines = [
                    f"━━━ CALORIES: {energy_kcal:.2f} kcal ━━━",
                    "",
                ]
                max_label = max(len(label) for label, _ in NUTRIENT_DISPLAY.items())
                for field, (label, unit) in NUTRIENT_DISPLAY.items():
                    if field in nutrients and field != "energy_kcal":
                        entry_lines.append(f"{label:<{max_label}} : {nutrients[field]:>8.2f} {unit}")
                entry_lines += [
                    f"{extra['name'].title():<{max_label}} : {extra['value']:>8.2f} {extra['unit']}"
                    for extra in result.get("consumed_additional_nutrients") or []
                ]
                entry = {
                    "title": f"{raw[:40]} \u2014 {energy_kcal:.0f} kcal",
                    "text": f"Consumed: {raw}\n\n" + "\n".join(entry_lines),
                    "calories_kcal": energy_kcal,
                }
                st.session_state.log.append(entry)
                st.session_state.result = None
                st.session_state.confirmed = False
                st.rerun()
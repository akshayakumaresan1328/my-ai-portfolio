import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st


MENU_PATH = Path(__file__).with_name("restaurant_menu.csv")
SIDE_DISHES = {
    "French Fries",
    "Garlic Bread",
    "Greek Salad",
    "Medu Vada",
    "Spring Rolls",
    "Veg Manchow Soup",
}
CUISINES = ["South Indian", "Chinese", "Italian", "Continental", "Dessert", "Beverage"]
DIET_OPTIONS = ["Any", "Vegetarian", "Non-vegetarian"]


def extract_preferences(text):
    """Extract the supported preference fields from a free-text request."""
    lowered = text.lower()

    diet = None
    if re.search(r"\b(vegetarian|veg|meatless)\b", lowered):
        diet = "Vegetarian"
    elif re.search(r"\b(non[- ]vegetarian|nonveg|non-veg|meat|chicken|fish)\b", lowered):
        diet = "Non-vegetarian"

    budget = None
    budget_match = re.search(
        r"(?:under|below|within|less than|budget(?: of)?|₹|rs\.?|inr)\s*"
        r"(?:₹|rs\.?|inr)?\s*(\d{2,5})"
        r"|(\d{2,5})\s*(?:rupees|rs\.?|inr)",
        lowered,
    )
    if budget_match:
        budget = int(next(group for group in budget_match.groups() if group))

    spice = None
    spice_match = re.search(r"\bspice(?: level)?\s*(?:of\s*)?([1-5])\b", lowered)
    if spice_match:
        spice = int(spice_match.group(1))
    elif re.search(r"\b(mild|not spicy|less spicy)\b", lowered):
        spice = 1
    elif re.search(r"\b(medium|moderately spicy)\b", lowered):
        spice = 3
    elif re.search(r"\b(very spicy|hot|spicy)\b", lowered):
        spice = 5

    cuisine = None
    cuisine_aliases = {
        "South Indian": ("south indian", "south-indian"),
        "Chinese": ("chinese",),
        "Italian": ("italian",),
        "Continental": ("continental",),
        "Dessert": ("dessert",),
        "Beverage": ("beverage", "drink"),
    }
    for cuisine_name, aliases in cuisine_aliases.items():
        if any(alias in lowered for alias in aliases):
            cuisine = cuisine_name
            break

    return {
        "diet": diet,
        "budget": budget,
        "spice": spice,
        "cuisine": cuisine,
    }


def is_diet_compatible(dish, diet):
    if diet == "Vegetarian":
        return dish["veg"].strip().lower() == "yes"
    if diet == "Non-vegetarian":
        return dish["veg"].strip().lower() == "no"
    return True


def preference_score(dish, preferences):
    score = 0.0
    if preferences["cuisine"]:
        score += 5 if dish["cuisine"] == preferences["cuisine"] else 0
    if preferences["spice"] is not None:
        score -= abs(int(dish["spice_level"]) - preferences["spice"])
    return score


def recommend_dishes(menu, preferences, budget, limit=3):
    eligible = menu[
        (menu["price"] <= budget)
        & menu.apply(lambda dish: is_diet_compatible(dish, preferences["diet"]), axis=1)
    ].copy()
    eligible["_score"] = eligible.apply(
        lambda dish: preference_score(dish, preferences), axis=1
    )
    eligible = eligible.sort_values(
        ["_score", "price", "dish_name"], ascending=[False, True, True]
    )
    return eligible.head(limit).drop(columns="_score")


def dish_reason(dish, preferences, budget):
    details = []
    if preferences["cuisine"] and dish["cuisine"] == preferences["cuisine"]:
        details.append(f"matches your {preferences['cuisine']} preference")
    if preferences["diet"]:
        details.append(f"fits your {preferences['diet'].lower()} preference")
    if preferences["spice"] is not None:
        difference = abs(int(dish["spice_level"]) - preferences["spice"])
        if difference == 0:
            details.append("matches your spice preference")
        elif difference == 1:
            details.append("is close to your preferred spice level")
    details.append(f"costs ₹{int(dish['price'])}, within your ₹{budget} budget")
    return " and ".join(details[:2]) + (f"; {details[-1]}" if len(details) > 2 else ".")


def find_combo(menu, preferences, budget):
    mains = menu[
        (~menu["dish_name"].isin(SIDE_DISHES))
        & menu.apply(lambda dish: is_diet_compatible(dish, preferences["diet"]), axis=1)
    ]
    sides = menu[
        menu["dish_name"].isin(SIDE_DISHES)
        & menu.apply(lambda dish: is_diet_compatible(dish, preferences["diet"]), axis=1)
    ]

    best_combo = None
    best_key = None
    for _, main in mains.iterrows():
        for _, side in sides.iterrows():
            total = int(main["price"]) + int(side["price"])
            if total > budget:
                continue
            score = preference_score(main, preferences) + preference_score(side, preferences)
            key = (score, -total)
            if best_key is None or key > best_key:
                best_key = key
                best_combo = (main, side, total)
    return best_combo


st.set_page_config(page_title="Restaurant Dish Recommender", page_icon="🍽️")
st.title("Restaurant Dish Recommender")
st.write("Tell us what you feel like eating, and we’ll find dishes that fit.")

try:
    menu = pd.read_csv(MENU_PATH)
except (OSError, pd.errors.ParserError) as error:
    st.error(f"Could not load the restaurant menu: {error}")
    st.stop()

required_columns = {"dish_name", "cuisine", "veg", "spice_level", "price"}
missing_columns = required_columns.difference(menu.columns)
if missing_columns:
    st.error(f"The menu is missing required columns: {', '.join(sorted(missing_columns))}")
    st.stop()

menu["price"] = pd.to_numeric(menu["price"], errors="coerce")
menu["spice_level"] = pd.to_numeric(menu["spice_level"], errors="coerce")
menu = menu.dropna(subset=["dish_name", "price", "spice_level"])

with st.form("preference_form"):
    request_text = st.text_area(
        "Describe your preferences",
        placeholder="For example: vegetarian Chinese food, medium spice, under ₹250",
        key="request_text",
    )
    extract_clicked = st.form_submit_button("Extract preferences")

if extract_clicked:
    st.session_state["extracted_preferences"] = extract_preferences(request_text)

extracted = st.session_state.get(
    "extracted_preferences",
    {"diet": None, "budget": None, "spice": None, "cuisine": None},
)

st.subheader("Your extracted preferences")
st.json(extracted)
st.caption("Review or adjust these values before getting recommendations.")

diet_index = DIET_OPTIONS.index(extracted["diet"]) + 1 if extracted["diet"] in DIET_OPTIONS else 0
cuisine_options = ["Any"] + CUISINES
cuisine_index = cuisine_options.index(extracted["cuisine"]) if extracted["cuisine"] in CUISINES else 0
spice_options = ["Any"] + list(range(1, 6))
spice_index = spice_options.index(extracted["spice"]) if extracted["spice"] in range(1, 6) else 0
default_budget = extracted["budget"] if extracted["budget"] is not None else 300

col1, col2 = st.columns(2)
with col1:
    diet_choice = st.selectbox("Diet", DIET_OPTIONS, index=diet_index)
    cuisine_choice = st.selectbox("Cuisine", cuisine_options, index=cuisine_index)
with col2:
    spice_choice = st.selectbox("Spice level", spice_options, index=spice_index)
    budget = st.number_input(
        "Maximum budget (₹) for a dish or combo",
        min_value=0,
        max_value=10000,
        value=min(max(int(default_budget), 0), 10000),
        step=10,
    )

preferences = {
    "diet": None if diet_choice == "Any" else diet_choice,
    "budget": int(budget),
    "spice": None if spice_choice == "Any" else spice_choice,
    "cuisine": None if cuisine_choice == "Any" else cuisine_choice,
}

st.subheader("Recommended dishes")
recommendations = recommend_dishes(menu, preferences, int(budget))
if recommendations.empty:
    st.info("No dishes match those preferences and budget. Try increasing the budget or changing a filter.")
else:
    cards = st.columns(3)
    for card, (_, dish) in zip(cards, recommendations.iterrows()):
        with card:
            st.markdown(f"### {dish['dish_name']}")
            st.markdown(f"**₹{int(dish['price'])}**")
            st.write(dish_reason(dish, preferences, int(budget)))

st.subheader("A combo within your budget")
combo = find_combo(menu, preferences, int(budget))
if combo is None:
    st.info("No main-and-side combo fits this budget and diet. Try increasing your budget.")
else:
    main, side, total = combo
    st.markdown(
        f"**{main['dish_name']} + {side['dish_name']}** — "
        f"₹{int(main['price'])} + ₹{int(side['price'])} = **₹{total}**"
    )
    st.write(
        f"{main['dish_name']} is the main; {side['dish_name']} is the side. "
        f"The combo is within your ₹{int(budget)} budget."
    )

"""The golden set: questions about Pagila with SQL that gives the right answer.

Scoring compares result sets, not SQL text (see score.py), so each gold query selects
only the columns that decide whether an answer is right. The agent may return more
columns, in any order. People are one `first || ' ' || last` column: the scorer also
accepts first and last name as two columns.

A turn may list several gold queries when more than one reading is sensible (e.g.
months as '2022-03' or as a timestamp). `clarify_ok` marks deliberately ambiguous
questions: asking a clarifying question passes, and so does any listed reading.

Facts the gold answers rely on (Pagila as loaded, payments Jan-Jul 2022) were checked
for ties: e.g. "top 2 most rented films", because places 3-7 are tied.
"""

from dataclasses import dataclass, field

NAME = "first_name || ' ' || last_name"
# Revenue per category, used by several cases.
CATEGORY_REVENUE = """
    FROM payment p JOIN rental r USING (rental_id) JOIN inventory i USING (inventory_id)
    JOIN film_category fc USING (film_id) JOIN category c USING (category_id)"""


@dataclass
class Turn:
    question: str
    gold: list[str] = field(default_factory=list)  # empty: must ask a clarifying question
    clarify_ok: bool = False
    ordered: bool = False  # compare row order too
    top: bool = False  # "which X has the most?": a ranked list with X first also passes


@dataclass
class Case:
    id: str
    category: str  # simple | join | aggregate | follow-up | ambiguous
    turns: list[Turn]


def one(id: str, category: str, question: str, *gold: str, **kw) -> Case:
    return Case(id, category, [Turn(question, list(gold), **kw)])


def months(where: str = "") -> list[str]:
    """Revenue per month, with the month written three common ways."""
    base = f"{CATEGORY_REVENUE} {where} GROUP BY 1"
    return [
        f"SELECT to_char(payment_date, 'YYYY-MM'), sum(amount) {base}",
        f"SELECT date_trunc('month', payment_date), sum(amount) {base}",
        f"SELECT extract(month FROM payment_date), sum(amount) {base}",
    ]


CASES = [
    # --- simple: one table ---
    one("film-count", "simple", "How many films are there?", "SELECT count(*) FROM film"),
    one(
        "films-per-rating",
        "simple",
        "How many films are there for each rating?",
        "SELECT rating, count(*) FROM film GROUP BY rating",
    ),
    one(
        "long-films",
        "simple",
        "How many films are longer than 3 hours?",
        "SELECT count(*) FROM film WHERE length > 180",
    ),
    one(
        "rate-by-rating",
        "simple",
        "What is the average rental rate for each rating?",
        "SELECT rating, avg(rental_rate) FROM film GROUP BY rating",
    ),
    one(
        "open-rentals",
        "simple",
        "How many rentals have not been returned yet?",
        "SELECT count(*) FROM rental WHERE return_date IS NULL",
    ),
    one(
        "march-revenue",
        "simple",
        "What was the total revenue in March 2022?",
        "SELECT sum(amount) FROM payment "
        "WHERE payment_date >= '2022-03-01' AND payment_date < '2022-04-01'",
    ),
    # --- join: two or more tables ---
    one(
        "penelope-films",
        "join",
        "How many films has Penelope Guiness acted in?",
        "SELECT count(*) FROM film_actor JOIN actor USING (actor_id) "
        "WHERE first_name = 'PENELOPE' AND last_name = 'GUINESS'",
    ),
    one(
        "action-films",
        "join",
        "How many films are in the Action category?",
        "SELECT count(*) FROM film_category JOIN category USING (category_id) "
        "WHERE name = 'Action'",
    ),
    one(
        "top-country",
        "join",
        "Which country has the most customers?",
        "SELECT co.country FROM customer JOIN address USING (address_id) "
        "JOIN city USING (city_id) JOIN country co USING (country_id) "
        "GROUP BY co.country ORDER BY count(*) DESC LIMIT 1",
        top=True,
    ),
    one(
        "store2-films",
        "join",
        "How many different films does store 2 have in its inventory?",
        "SELECT count(DISTINCT film_id) FROM inventory WHERE store_id = 2",
    ),
    one(
        "never-rented",
        "join",
        "How many films have never been rented?",
        "SELECT count(*) FROM film f WHERE NOT EXISTS (SELECT 1 FROM rental r "
        "JOIN inventory i USING (inventory_id) WHERE i.film_id = f.film_id)",
    ),
    one(
        "staff-payments",
        "join",
        "Which staff member processed the most payments?",
        f"SELECT {NAME} FROM payment JOIN staff USING (staff_id) "
        "GROUP BY staff_id, 1 ORDER BY count(*) DESC LIMIT 1",
        top=True,
    ),
    # --- aggregate: grouping, ranking, HAVING ---
    one(
        "top-customers",
        "aggregate",
        "Who are the top 5 customers by total payments?",
        f"SELECT {NAME}, sum(amount) FROM payment JOIN customer USING (customer_id) "
        "GROUP BY customer_id, 1 ORDER BY 2 DESC LIMIT 5",
    ),
    one(
        "top-actor",
        "aggregate",
        "Which actor has appeared in the most films?",
        f"SELECT {NAME} FROM film_actor JOIN actor USING (actor_id) "
        "GROUP BY actor_id, 1 ORDER BY count(*) DESC LIMIT 1",
        top=True,
    ),
    one(
        "most-rented",
        "aggregate",
        "What are the 2 most rented films?",
        "SELECT title FROM rental JOIN inventory USING (inventory_id) JOIN film USING (film_id) "
        "GROUP BY film_id, title ORDER BY count(*) DESC LIMIT 2",
    ),
    one(
        "top-categories",
        "aggregate",
        "What are the top 3 film categories by revenue?",
        f"SELECT c.name, sum(p.amount) {CATEGORY_REVENUE} GROUP BY c.name ORDER BY 2 DESC LIMIT 3",
    ),
    one(
        "avg-length-category",
        "aggregate",
        "What is the average film length in each category?",
        "SELECT c.name, avg(f.length) FROM film f JOIN film_category USING (film_id) "
        "JOIN category c USING (category_id) GROUP BY c.name",
    ),
    one(
        "big-renters",
        "aggregate",
        "How many customers have made more than 40 rentals?",
        "SELECT count(*) FROM (SELECT customer_id FROM rental "
        "GROUP BY customer_id HAVING count(*) > 40) t",
    ),
    one(
        "big-categories",
        "aggregate",
        "Which categories have more than 70 films?",
        "SELECT name FROM film_category JOIN category USING (category_id) "
        "GROUP BY name HAVING count(*) > 70",
    ),
    one(
        "monthly-revenue",
        "aggregate",
        "What was the revenue in each month?",
        "SELECT to_char(payment_date, 'YYYY-MM'), sum(amount) FROM payment GROUP BY 1",
        "SELECT date_trunc('month', payment_date), sum(amount) FROM payment GROUP BY 1",
        "SELECT extract(month FROM payment_date), sum(amount) FROM payment GROUP BY 1",
    ),
    # --- follow-up: the second question edits the first query ---
    Case(
        "fu-rating-filter",
        "follow-up",
        [
            Turn(
                "How many films are in each category?",
                [
                    "SELECT name, count(*) FROM film_category JOIN category USING (category_id) "
                    "GROUP BY name"
                ],
            ),
            Turn(
                "Now only count films rated R.",
                [
                    "SELECT c.name, count(*) FROM film f JOIN film_category USING (film_id) "
                    "JOIN category c USING (category_id) WHERE f.rating = 'R' GROUP BY c.name"
                ],
            ),
        ],
    ),
    Case(
        "fu-next-month",
        "follow-up",
        [
            Turn(
                "What was the total revenue in April 2022?",
                [
                    "SELECT sum(amount) FROM payment "
                    "WHERE payment_date >= '2022-04-01' AND payment_date < '2022-05-01'"
                ],
            ),
            Turn(
                "And in May?",
                [
                    "SELECT sum(amount) FROM payment "
                    "WHERE payment_date >= '2022-05-01' AND payment_date < '2022-06-01'"
                ],
            ),
        ],
    ),
    Case(
        "fu-store-filter",
        "follow-up",
        [
            Turn(
                "What are the 2 most rented films?",
                [
                    "SELECT title FROM rental JOIN inventory USING (inventory_id) "
                    "JOIN film USING (film_id) GROUP BY film_id, title "
                    "ORDER BY count(*) DESC LIMIT 2"
                ],
            ),
            Turn(
                "Now only count rentals from store 2, and show the top 5.",
                [
                    "SELECT title FROM rental JOIN inventory i USING (inventory_id) "
                    "JOIN film USING (film_id) WHERE i.store_id = 2 "
                    "GROUP BY film_id, title ORDER BY count(*) DESC LIMIT 5"
                ],
            ),
        ],
    ),
    Case(
        "fu-by-month",
        "follow-up",
        [
            Turn(
                "What was the total revenue from Action films?",
                [f"SELECT sum(p.amount) {CATEGORY_REVENUE} WHERE c.name = 'Action'"],
            ),
            Turn("Break that down by month.", months("WHERE c.name = 'Action'")),
        ],
    ),
    Case(
        "fu-add-column",
        "follow-up",
        [
            Turn(
                "Who are the 5 customers with the most rentals?",
                [
                    f"SELECT {NAME} FROM rental JOIN customer USING (customer_id) "
                    "GROUP BY customer_id, 1 ORDER BY count(*) DESC LIMIT 5"
                ],
            ),
            Turn(
                "Show how much each of them paid in total too.",
                [
                    f"SELECT {NAME}, sum(p.amount) FROM payment p "
                    "JOIN customer USING (customer_id) "
                    "WHERE customer_id IN (SELECT customer_id FROM rental GROUP BY customer_id "
                    "ORDER BY count(*) DESC LIMIT 5) GROUP BY customer_id, 1"
                ],
            ),
        ],
    ),
    Case(
        "fu-answer-clarification",
        "follow-up",
        [
            Turn(
                "Which store is doing best?",
                [
                    "SELECT store_id FROM payment JOIN staff USING (staff_id) "
                    "GROUP BY store_id ORDER BY sum(amount) DESC LIMIT 1",
                    "SELECT i.store_id FROM rental JOIN inventory i USING (inventory_id) "
                    "GROUP BY i.store_id ORDER BY count(*) DESC LIMIT 1",
                    # The built-in view names stores by city, e.g. "Woodridge,Australia".
                    "SELECT store FROM sales_by_store ORDER BY total_sales DESC LIMIT 1",
                ],
                clarify_ok=True,
                top=True,
            ),
            Turn(
                "I mean by total revenue. Show both stores.",
                [
                    "SELECT store_id, sum(amount) FROM payment JOIN staff USING (staff_id) "
                    "GROUP BY store_id",
                    "SELECT i.store_id, sum(p.amount) FROM payment p JOIN rental USING (rental_id) "
                    "JOIN inventory i USING (inventory_id) GROUP BY i.store_id",
                    "SELECT store, total_sales FROM sales_by_store",
                ],
            ),
        ],
    ),
    # --- ambiguous: asking passes; so does answering with a sensible reading ---
    one(
        "amb-customers",
        "ambiguous",
        "How many customers do we have?",
        "SELECT count(*) FROM customer",
        "SELECT count(*) FROM customer WHERE active = 1",
        clarify_ok=True,
    ),
    one(
        "amb-top-customer",
        "ambiguous",
        "Who is our top customer?",
        f"SELECT {NAME} FROM payment JOIN customer USING (customer_id) "
        "GROUP BY customer_id, 1 ORDER BY sum(amount) DESC LIMIT 1",
        f"SELECT {NAME} FROM rental JOIN customer USING (customer_id) "
        "GROUP BY customer_id, 1 ORDER BY count(*) DESC LIMIT 1",
        clarify_ok=True,
        top=True,
    ),
    one(
        "amb-popular-category",
        "ambiguous",
        "What is the most popular category?",
        "SELECT name FROM category WHERE name = 'Sports'",  # every reading gives Sports
        clarify_ok=True,
        top=True,
    ),
]

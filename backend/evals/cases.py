"""Pagila Text-to-SQL golden evaluation set.

PostgreSQL / Pagila. Gold entries are executable reference SQL, not SQL templates.
The evaluator should compare normalized result sets (not SQL strings), with numeric
tolerance for FLOAT/NUMERIC results. Run against a fixed database snapshot.

Important:
- `gold` may contain equivalent SQL alternatives.
- `clarify_ok=True` means a clarification request is an acceptable response.
- Multi-turn cases must be evaluated as conversations, not isolated prompts.
- `top=True` is only appropriate when the scorer supports ranked-list answers.
- Avoid asserting exact row order unless `ordered=True`.
"""

from dataclasses import dataclass, field


@dataclass
class Turn:
    question: str
    gold: list[str] = field(default_factory=list)
    clarify_ok: bool = False
    ordered: bool = False
    top: bool = False


@dataclass
class Case:
    id: str
    category: str
    turns: list[Turn]


def one(case_id: str, category: str, question: str, *gold: str, **kwargs) -> Case:
    return Case(case_id, category, [Turn(question, list(gold), **kwargs)])


NAME = "first_name || ' ' || last_name"

CATEGORY_REVENUE = """
FROM payment p
JOIN rental r USING (rental_id)
JOIN inventory i USING (inventory_id)
JOIN film_category fc USING (film_id)
JOIN category c USING (category_id)
"""

# Aggregate payment once per film before joining to the film dimension.
FILM_REVENUE = """
SELECT i.film_id, SUM(p.amount) AS revenue
FROM payment p
JOIN rental r USING (rental_id)
JOIN inventory i USING (inventory_id)
GROUP BY i.film_id
"""

# Rank films within each category; include stable tie-breaking.
RANKED_FILMS_BY_CATEGORY = f"""
SELECT c.name AS category, f.film_id, f.title,
       COALESCE(fr.revenue, 0) AS revenue,
       ROW_NUMBER() OVER (
           PARTITION BY c.category_id
           ORDER BY COALESCE(fr.revenue, 0) DESC, f.film_id
       ) AS rn
FROM film f
JOIN film_category fc USING (film_id)
JOIN category c USING (category_id)
LEFT JOIN ({FILM_REVENUE}) fr USING (film_id)
"""

ALL_CATEGORY_CUSTOMERS = """
SELECT r.customer_id
FROM rental r
JOIN inventory i USING (inventory_id)
JOIN film_category fc USING (film_id)
GROUP BY r.customer_id
HAVING COUNT(DISTINCT fc.category_id) = (SELECT COUNT(*) FROM category)
"""

CASES = [
    # ------------------------------------------------------------------
    # SIMPLE: basic filters, counts, NULLs, and scalar aggregates
    # ------------------------------------------------------------------
    one("s01-film-count", "simple", "How many films are there?", "SELECT COUNT(*) FROM film"),
    one(
        "s02-film-rating-counts",
        "simple",
        "How many films are there for each rating?",
        "SELECT rating, COUNT(*) FROM film GROUP BY rating",
    ),
    one(
        "s03-films-over-180",
        "simple",
        "How many films are longer than 180 minutes?",
        "SELECT COUNT(*) FROM film WHERE length > 180",
    ),
    one(
        "s04-average-rate-rating",
        "simple",
        "What is the average rental rate for each film rating?",
        "SELECT rating, AVG(rental_rate) FROM film GROUP BY rating",
    ),
    one(
        "s05-unreturned-rentals",
        "simple",
        "How many rentals have not been returned?",
        "SELECT COUNT(*) FROM rental WHERE return_date IS NULL",
    ),
    one(
        "s06-march-revenue",
        "simple",
        "What was the total payment revenue in March 2022?",
        """SELECT SUM(amount) FROM payment
           WHERE payment_date >= TIMESTAMP '2022-03-01'
             AND payment_date < TIMESTAMP '2022-04-01'""",
    ),
    one(
        "s07-films-no-language",
        "simple",
        "How many films have no original language specified?",
        "SELECT COUNT(*) FROM film WHERE original_language_id IS NULL",
    ),
    one(
        "s08-special-feature-count",
        "simple",
        "How many films have both Trailers and Deleted Scenes as special features?",
        """SELECT COUNT(*) FROM film
           WHERE special_features @> ARRAY['Trailers', 'Deleted Scenes']::text[]""",
    ),
    # ------------------------------------------------------------------
    # JOINS: relationship traversal and anti-joins
    # ------------------------------------------------------------------
    one(
        "j01-penelope-films",
        "join",
        "How many films has Penelope Guiness acted in?",
        """SELECT COUNT(*) FROM film_actor
           JOIN actor USING (actor_id)
           WHERE first_name = 'PENELOPE' AND last_name = 'GUINESS'""",
    ),
    one(
        "j02-action-film-count",
        "join",
        "How many films belong to the Action category?",
        """SELECT COUNT(*) FROM film_category
           JOIN category USING (category_id) WHERE name = 'Action'""",
    ),
    one(
        "j03-store2-distinct-films",
        "join",
        "How many distinct films are stocked by store 2?",
        "SELECT COUNT(DISTINCT film_id) FROM inventory WHERE store_id = 2",
    ),
    one(
        "j04-never-rented-count",
        "join",
        "How many films have never been rented?",
        """SELECT COUNT(*) FROM film f
           WHERE NOT EXISTS (
             SELECT 1 FROM inventory i
             JOIN rental r USING (inventory_id)
             WHERE i.film_id = f.film_id
           )""",
    ),
    one(
        "j05-country-most-customers",
        "join",
        "Which country has the most customers?",
        """SELECT co.country FROM customer cu
           JOIN address a USING (address_id)
           JOIN city ci USING (city_id)
           JOIN country co USING (country_id)
           GROUP BY co.country ORDER BY COUNT(*) DESC, co.country LIMIT 1""",
        top=True,
    ),
    one(
        "j06-staff-most-payments",
        "join",
        "Which staff member processed the most payments?",
        f"""SELECT {NAME} FROM payment
            JOIN staff USING (staff_id)
            GROUP BY staff_id, first_name, last_name
            ORDER BY COUNT(*) DESC, staff_id LIMIT 1""",
        top=True,
    ),
    one(
        "j07-films-both-stores",
        "join",
        "How many distinct films are stocked in both store 1 and store 2?",
        """SELECT COUNT(*) FROM (
             SELECT film_id FROM inventory WHERE store_id = 1
             INTERSECT
             SELECT film_id FROM inventory WHERE store_id = 2
           ) x""",
    ),
    one(
        "j08-films-only-store1",
        "join",
        "How many distinct films are stocked by store 1 but not store 2?",
        """SELECT COUNT(*) FROM (
             SELECT film_id FROM inventory WHERE store_id = 1
             EXCEPT
             SELECT film_id FROM inventory WHERE store_id = 2
           ) x""",
    ),
    one(
        "j09-actors-five-categories",
        "join",
        "How many actors have appeared in films from at least five distinct categories?",
        """SELECT COUNT(*) FROM (
             SELECT fa.actor_id
             FROM film_actor fa
             JOIN film_category fc USING (film_id)
             GROUP BY fa.actor_id
             HAVING COUNT(DISTINCT fc.category_id) >= 5
           ) x""",
    ),
    # ------------------------------------------------------------------
    # AGGREGATION: HAVING, distinct counts, rankings, revenue
    # ------------------------------------------------------------------
    one(
        "a01-top-customers-spend",
        "aggregate",
        "Who are the five customers with the highest total payments?",
        f"""SELECT {NAME}, SUM(p.amount)
            FROM payment p JOIN customer USING (customer_id)
            GROUP BY customer_id, first_name, last_name
            ORDER BY SUM(p.amount) DESC, customer_id LIMIT 5""",
    ),
    one(
        "a02-top-rented-films",
        "aggregate",
        "What are the two most frequently rented films?",
        """SELECT f.title, COUNT(*) AS rentals
           FROM rental r JOIN inventory i USING (inventory_id)
           JOIN film f USING (film_id)
           GROUP BY f.film_id, f.title
           ORDER BY rentals DESC, f.film_id LIMIT 2""",
    ),
    one(
        "a03-category-revenue-top3",
        "aggregate",
        "What are the top three film categories by payment revenue?",
        f"""SELECT c.name, SUM(p.amount)
            {CATEGORY_REVENUE}
            GROUP BY c.category_id, c.name
            ORDER BY SUM(p.amount) DESC, c.category_id LIMIT 3""",
    ),
    one(
        "a04-category-average-length",
        "aggregate",
        "What is the average film length in each category?",
        """SELECT c.name, AVG(f.length)
           FROM film f JOIN film_category USING (film_id)
           JOIN category c USING (category_id)
           GROUP BY c.category_id, c.name""",
    ),
    one(
        "a05-customers-over-40-rentals",
        "aggregate",
        "How many customers have made more than 40 rentals?",
        """SELECT COUNT(*) FROM (
             SELECT customer_id FROM rental
             GROUP BY customer_id HAVING COUNT(*) > 40
           ) x""",
    ),
    one(
        "a06-categories-over-70-films",
        "aggregate",
        "Which categories contain more than 70 films?",
        """SELECT c.name FROM film_category fc
           JOIN category c USING (category_id)
           GROUP BY c.category_id, c.name HAVING COUNT(*) > 70""",
    ),
    one(
        "a07-top-actor-films",
        "aggregate",
        "Which actor has appeared in the most films?",
        f"""SELECT {NAME} FROM film_actor
            JOIN actor USING (actor_id)
            GROUP BY actor_id, first_name, last_name
            ORDER BY COUNT(*) DESC, actor_id LIMIT 1""",
        top=True,
    ),
    one(
        "a08-customers-15-categories",
        "aggregate",
        "How many customers have rented films from at least 15 different categories?",
        """SELECT COUNT(*) FROM (
             SELECT r.customer_id FROM rental r
             JOIN inventory i USING (inventory_id)
             JOIN film_category fc USING (film_id)
             GROUP BY r.customer_id HAVING COUNT(DISTINCT fc.category_id) >= 15
           ) x""",
    ),
    # One rental has six payments, so joining to payment overcounts rentals.
    one(
        "a09-category-rentals-customers",
        "aggregate",
        "For each category, show its number of rentals and distinct customers.",
        """SELECT c.name, COUNT(*), COUNT(DISTINCT r.customer_id)
           FROM rental r JOIN inventory i USING (inventory_id)
           JOIN film_category fc USING (film_id)
           JOIN category c USING (category_id)
           GROUP BY c.category_id, c.name""",
    ),
    one(
        "a10-category-revenue-share",
        "aggregate",
        "For each category, what percentage of all payment revenue did it generate?",
        f"""SELECT c.name,
                   100.0 * SUM(p.amount) / (SELECT SUM(amount) FROM payment)
            {CATEGORY_REVENUE}
            GROUP BY c.category_id, c.name""",
    ),
    # ------------------------------------------------------------------
    # TEMPORAL: fixed snapshot boundaries, month grouping, intervals
    # ------------------------------------------------------------------
    one(
        "t01-monthly-revenue",
        "temporal",
        "Show total payment revenue for each month.",
        """SELECT TO_CHAR(payment_date, 'YYYY-MM'), SUM(amount)
           FROM payment GROUP BY 1""",
        """SELECT DATE_TRUNC('month', payment_date), SUM(amount)
           FROM payment GROUP BY 1""",
    ),
    one(
        "t02-monthly-distinct-payers",
        "temporal",
        "For each month, show revenue and the number of distinct customers who paid.",
        """SELECT DATE_TRUNC('month', payment_date),
                  SUM(amount), COUNT(DISTINCT customer_id)
           FROM payment GROUP BY 1""",
    ),
    one(
        "t03-highest-revenue-month",
        "temporal",
        "Which month had the highest payment revenue?",
        """SELECT DATE_TRUNC('month', payment_date)
           FROM payment GROUP BY 1
           ORDER BY SUM(amount) DESC, DATE_TRUNC('month', payment_date)
           LIMIT 1""",
        top=True,
    ),
    one(
        "t04-action-monthly-revenue",
        "temporal",
        "Show Action category revenue by month.",
        f"""SELECT DATE_TRUNC('month', p.payment_date), SUM(p.amount)
            {CATEGORY_REVENUE}
            WHERE c.name = 'Action'
            GROUP BY 1""",
    ),
    one(
        "t05-running-revenue",
        "temporal",
        "Show monthly revenue and its cumulative running total, oldest month first.",
        """SELECT month, revenue,
                  SUM(revenue) OVER (ORDER BY month)
           FROM (
             SELECT DATE_TRUNC('month', payment_date) AS month, SUM(amount) AS revenue
             FROM payment GROUP BY 1
           ) m""",
        ordered=True,
    ),
    one(
        "t06-longest-rental-overdue",
        "temporal",
        "How many returned rentals exceeded the film's rental duration, "
        "comparing exact timestamps?",
        """SELECT COUNT(*) FROM rental r
           JOIN inventory i USING (inventory_id)
           JOIN film f USING (film_id)
           WHERE r.return_date IS NOT NULL
             AND r.return_date > r.rental_date + f.rental_duration * INTERVAL '1 day'""",
    ),
    # ------------------------------------------------------------------
    # COMPLEX: window functions, nested aggregates, anti-joins, fan-out
    # ------------------------------------------------------------------
    one(
        "c01-top-film-per-category",
        "complex",
        "Which film earned the most payment revenue in each category?",
        f"""SELECT category, title FROM ({RANKED_FILMS_BY_CATEGORY}) ranked
            WHERE rn = 1""",
    ),
    one(
        "c02-top-three-films-per-category",
        "complex",
        "Show the top three films by payment revenue within each category.",
        f"""SELECT category, title, revenue FROM ({RANKED_FILMS_BY_CATEGORY}) ranked
            WHERE rn <= 3""",
    ),
    one(
        "c03-films-above-category-average",
        "complex",
        "How many films are longer than the average film length in their own category?",
        """SELECT COUNT(*) FROM (
             SELECT f.film_id, f.length,
                    AVG(f.length) OVER (PARTITION BY fc.category_id) AS category_avg
             FROM film f JOIN film_category fc USING (film_id)
           ) x WHERE length > category_avg""",
    ),
    one(
        "c04-median-length-category",
        "complex",
        "What is the median film length for each category?",
        """SELECT c.name, percentile_cont(0.5) WITHIN GROUP (ORDER BY f.length)
           FROM film f JOIN film_category USING (film_id)
           JOIN category c USING (category_id)
           GROUP BY c.category_id, c.name""",
    ),
    one(
        "c05-films-count-and-revenue-by-rating",
        "complex",
        "For each film rating, show the number of films and total payment revenue generated by "
        "those films, including films with no rentals.",
        """SELECT f.rating, COUNT(*), COALESCE(SUM(fr.revenue), 0)
           FROM film f
           LEFT JOIN (
             SELECT i.film_id, SUM(p.amount) AS revenue
             FROM payment p JOIN rental r USING (rental_id)
             JOIN inventory i USING (inventory_id)
             GROUP BY i.film_id
           ) fr USING (film_id)
           GROUP BY f.rating""",
    ),
    # Third place is tied in Sports: either customer, or both, is right.
    one(
        "c06-category-customer-top3",
        "complex",
        "For each category, show the top three customers by total payment amount spent on "
        "films in that category.",
        *(
            f"""SELECT category, customer, spent FROM (
                  SELECT c.name AS category, cu.first_name || ' ' || cu.last_name AS customer,
                         SUM(p.amount) AS spent,
                         {rank} OVER (
                           PARTITION BY c.category_id ORDER BY SUM(p.amount) DESC{tie_break}
                         ) AS place
                  {CATEGORY_REVENUE} JOIN customer cu ON cu.customer_id = r.customer_id
                  GROUP BY c.category_id, c.name, cu.customer_id
                ) x WHERE place <= 3"""
            for rank, tie_break in (
                ("ROW_NUMBER()", ", cu.customer_id"),
                ("ROW_NUMBER()", ", cu.customer_id DESC"),
                ("RANK()", ""),
            )
        ),
    ),
    one(
        "c07-category-top-customer-share",
        "complex",
        "For each category, identify the highest-spending customer and the percentage of that "
        "category's revenue they contributed.",
        f"""SELECT category, customer, 100.0 * spent / category_total FROM (
              SELECT c.name AS category, cu.first_name || ' ' || cu.last_name AS customer,
                     SUM(p.amount) AS spent,
                     SUM(SUM(p.amount)) OVER (PARTITION BY c.category_id) AS category_total,
                     ROW_NUMBER() OVER (
                       PARTITION BY c.category_id ORDER BY SUM(p.amount) DESC
                     ) AS place
              {CATEGORY_REVENUE} JOIN customer cu ON cu.customer_id = r.customer_id
              GROUP BY c.category_id, c.name, cu.customer_id
            ) x WHERE place = 1""",
    ),
    one(
        "c08-customer-longest-rental-gap",
        "complex",
        "Which customer had the longest gap between two consecutive rental dates, and how many "
        "days was the gap?",
        # The gap is 126 days 17 hours: exact, whole days, or calendar days are all fine.
        *(
            f"""SELECT {NAME}, {days} FROM (
                  SELECT customer_id, rental_date - LAG(rental_date) OVER (
                    PARTITION BY customer_id ORDER BY rental_date, rental_id
                  ) AS gap FROM rental
                ) g JOIN customer USING (customer_id)
                WHERE gap IS NOT NULL ORDER BY gap DESC LIMIT 1"""
            for days in (
                "gap",
                "EXTRACT(EPOCH FROM gap) / 86400",
                "EXTRACT(DAY FROM gap)",
                "CEIL(EXTRACT(EPOCH FROM gap) / 86400)",
            )
        ),
        top=True,
    ),
    one(
        "c09-customer-first-last-rental",
        "complex",
        "For the five customers with the most rentals, show their first rental date, latest "
        "rental date, and total rental count.",
        *(
            f"""SELECT {NAME}, MIN(rental_date){cast}, MAX(rental_date){cast}, COUNT(*)
                FROM rental JOIN customer USING (customer_id)
                GROUP BY customer_id, first_name, last_name
                ORDER BY COUNT(*) DESC LIMIT 5"""
            for cast in ("", "::date")
        ),
    ),
    one(
        "c10-all-category-customers",
        "complex",
        "How many customers have rented at least one film from every film category?",
        f"SELECT COUNT(*) FROM ({ALL_CATEGORY_CUSTOMERS}) x",
    ),
    one(
        "c11-film-never-rented-by-category",
        "complex",
        "For each category, how many films have never been rented? Include categories with none.",
        """SELECT c.name, COUNT(*) FILTER (WHERE NOT EXISTS (
             SELECT 1 FROM inventory i JOIN rental r USING (inventory_id)
             WHERE i.film_id = fc.film_id
           ))
           FROM film_category fc JOIN category c USING (category_id)
           GROUP BY c.category_id, c.name""",
    ),
    one(
        "c12-actor-pairs",
        "complex",
        "Which pair of actors has appeared together in the greatest number of films?",
        """SELECT a.first_name || ' ' || a.last_name, b.first_name || ' ' || b.last_name
           FROM film_actor x
           JOIN film_actor y ON x.film_id = y.film_id AND x.actor_id < y.actor_id
           JOIN actor a ON a.actor_id = x.actor_id
           JOIN actor b ON b.actor_id = y.actor_id
           GROUP BY a.actor_id, b.actor_id
           ORDER BY COUNT(*) DESC LIMIT 1""",
        top=True,
    ),
    one(
        "c13-special-features-array",
        "complex",
        "How many films have Deleted Scenes but do not have Trailers?",
        """SELECT COUNT(*) FROM film
           WHERE 'Deleted Scenes' = ANY(special_features)
             AND NOT ('Trailers' = ANY(special_features))""",
    ),
    one(
        "c14-top50-customer-revenue-share",
        "complex",
        "What percentage of all payment revenue came from the 50 customers "
        "with the highest total payments?",
        """WITH customer_spend AS (
             SELECT customer_id, SUM(amount) AS spent
             FROM payment GROUP BY customer_id
           ), ranked AS (
             SELECT *, ROW_NUMBER() OVER (ORDER BY spent DESC, customer_id) AS rn
             FROM customer_spend
           )
           SELECT 100.0 * SUM(spent) FILTER (WHERE rn <= 50)
                        / SUM(spent)
           FROM ranked""",
    ),
    one(
        "c15-store-revenue-rentals",
        "complex",
        "For each store, based on the copies it stocks, show total rental count, total payment "
        "revenue, and average payment revenue per rental.",
        """SELECT i.store_id, COUNT(DISTINCT r.rental_id),
                  SUM(p.amount),
                  SUM(p.amount) / NULLIF(COUNT(DISTINCT r.rental_id), 0)
           FROM rental r
           JOIN inventory i USING (inventory_id)
           JOIN payment p USING (rental_id)
           GROUP BY i.store_id""",
    ),
    # ------------------------------------------------------------------
    # EDGE / ENTITY IDENTITY: NULL, duplicates, empty sets, fan-out
    # ------------------------------------------------------------------
    one(
        "e01-same-named-actors",
        "edge",
        "How many films has the actor named Susan Davis appeared in? "
        "If more than one actor has that name, keep their records separate.",
        """SELECT COUNT(*)
           FROM actor JOIN film_actor USING (actor_id)
           WHERE first_name = 'SUSAN' AND last_name = 'DAVIS'
           GROUP BY actor_id""",
    ),
    one(
        "e02-customers-no-payments",
        "edge",
        "How many customers have never made a payment?",
        """SELECT COUNT(*) FROM customer c
           WHERE NOT EXISTS (
             SELECT 1 FROM payment p WHERE p.customer_id = c.customer_id
           )""",
    ),
    one(
        "e03-zero-revenue-categories",
        "edge",
        "How many film categories have no payment revenue?",
        """SELECT COUNT(*) FROM category cat
           WHERE NOT EXISTS (
             SELECT 1 FROM payment p
             JOIN rental r USING (rental_id)
             JOIN inventory i USING (inventory_id)
             JOIN film_category fc USING (film_id)
             WHERE fc.category_id = cat.category_id
           )""",
    ),
    one(
        "e04-payment-count-vs-rental-count",
        "edge",
        "How many customers have a different number of rentals and payment records?",
        """SELECT COUNT(*) FROM customer c
           WHERE (SELECT COUNT(*) FROM rental r WHERE r.customer_id = c.customer_id)
              <> (SELECT COUNT(*) FROM payment p WHERE p.customer_id = c.customer_id)""",
    ),
    one(
        "e05-films-copies-per-store",
        "edge",
        "For each store, how many physical inventory copies does it hold?",
        "SELECT store_id, COUNT(*) FROM inventory GROUP BY store_id",
    ),
    # ------------------------------------------------------------------
    # FOLLOW-UP: evaluate each turn with prior conversation state intact
    # ------------------------------------------------------------------
    Case(
        "fu01-category-rating",
        "follow-up",
        [
            Turn(
                "How many films are in each category?",
                [
                    """SELECT c.name, COUNT(*) FROM film_category fc
               JOIN category c USING (category_id)
               GROUP BY c.category_id, c.name"""
                ],
            ),
            Turn(
                "Now only count films rated R.",
                [
                    """SELECT c.name, COUNT(*) FROM film f
               JOIN film_category fc USING (film_id)
               JOIN category c USING (category_id)
               WHERE f.rating = 'R'
               GROUP BY c.category_id, c.name"""
                ],
            ),
        ],
    ),
    Case(
        "fu02-month-change",
        "follow-up",
        [
            Turn(
                "What was total payment revenue in April 2022?",
                [
                    """SELECT SUM(amount) FROM payment
               WHERE payment_date >= TIMESTAMP '2022-04-01'
                 AND payment_date < TIMESTAMP '2022-05-01'"""
                ],
            ),
            Turn(
                "And in May 2022?",
                [
                    """SELECT SUM(amount) FROM payment
               WHERE payment_date >= TIMESTAMP '2022-05-01'
                 AND payment_date < TIMESTAMP '2022-06-01'"""
                ],
            ),
        ],
    ),
    Case(
        "fu03-filter-and-limit",
        "follow-up",
        [
            # Cutoffs avoid ties: places 3-7 tie overall, and places 2-5 tie at store 2.
            Turn(
                "What are the two most rented films?",
                [
                    """SELECT f.title FROM rental r
               JOIN inventory i USING (inventory_id)
               JOIN film f USING (film_id)
               GROUP BY f.film_id, f.title
               ORDER BY COUNT(*) DESC, f.film_id LIMIT 2"""
                ],
            ),
            Turn(
                "Only count rentals from store 2 and show the top five.",
                [
                    """SELECT f.title FROM rental r
               JOIN inventory i USING (inventory_id)
               JOIN film f USING (film_id)
               WHERE i.store_id = 2
               GROUP BY f.film_id, f.title
               ORDER BY COUNT(*) DESC, f.film_id LIMIT 5"""
                ],
            ),
        ],
    ),
    Case(
        "fu04-category-revenue-drilldown",
        "follow-up",
        [
            Turn(
                "What are the top three categories by payment revenue?",
                [
                    f"""SELECT c.name {CATEGORY_REVENUE}
                GROUP BY c.category_id, c.name
                ORDER BY SUM(p.amount) DESC, c.category_id LIMIT 3"""
                ],
            ),
            Turn(
                "For each of those categories, which film generated the most revenue?",
                [
                    f"""SELECT category, title FROM ({RANKED_FILMS_BY_CATEGORY}) q
                WHERE rn = 1
                  AND category IN (
                    SELECT c.name {CATEGORY_REVENUE}
                    GROUP BY c.category_id, c.name
                    ORDER BY SUM(p.amount) DESC, c.category_id LIMIT 3
                  )"""
                ],
            ),
        ],
    ),
    Case(
        "fu05-undo-and-change-metric",
        "follow-up",
        [
            Turn(
                "Who are the top five customers by total payment amount?",
                [
                    f"""SELECT {NAME} FROM payment JOIN customer USING (customer_id)
                GROUP BY customer_id, first_name, last_name
                ORDER BY SUM(amount) DESC, customer_id LIMIT 5"""
                ],
            ),
            Turn(
                "Only include customers associated with store 1.",
                [
                    f"""SELECT {NAME} FROM payment p
                JOIN customer c USING (customer_id)
                WHERE c.store_id = 1
                GROUP BY c.customer_id, c.first_name, c.last_name
                ORDER BY SUM(p.amount) DESC, c.customer_id LIMIT 5"""
                ],
            ),
            Turn(
                "Go back to all customers, but rank them by number of rentals instead.",
                [
                    f"""SELECT {NAME} FROM rental JOIN customer USING (customer_id)
                GROUP BY customer_id, first_name, last_name
                ORDER BY COUNT(*) DESC, customer_id LIMIT 5"""
                ],
            ),
        ],
    ),
    Case(
        "fu06-add-metric",
        "follow-up",
        [
            Turn(
                "Who are the five customers with the most rentals?",
                [
                    f"""SELECT {NAME} FROM rental JOIN customer USING (customer_id)
                GROUP BY customer_id, first_name, last_name
                ORDER BY COUNT(*) DESC, customer_id LIMIT 5"""
                ],
            ),
            Turn(
                "Show their total payment amount as well.",
                [
                    f"""SELECT {NAME}, COUNT(DISTINCT r.rental_id), SUM(p.amount)
                FROM customer c
                JOIN rental r USING (customer_id)
                JOIN payment p USING (rental_id)
                WHERE c.customer_id IN (
                  SELECT customer_id FROM rental GROUP BY customer_id
                  ORDER BY COUNT(*) DESC, customer_id LIMIT 5
                )
                GROUP BY c.customer_id, c.first_name, c.last_name"""
                ],
            ),
        ],
    ),
    # ------------------------------------------------------------------
    # AMBIGUITY: clarify rather than silently invent a business definition
    # ------------------------------------------------------------------
    one(
        "amb01-top-customer",
        "ambiguous",
        "Who is our top customer?",
        f"""SELECT {NAME} FROM payment JOIN customer USING (customer_id)
            GROUP BY customer_id, first_name, last_name
            ORDER BY SUM(amount) DESC LIMIT 1""",
        f"""SELECT {NAME} FROM rental JOIN customer USING (customer_id)
            GROUP BY customer_id, first_name, last_name
            ORDER BY COUNT(*) DESC LIMIT 1""",
        clarify_ok=True,
        top=True,
    ),
    one(
        "amb02-best-store",
        "ambiguous",
        "Which store is performing best?",
        """SELECT store_id FROM payment JOIN staff USING (staff_id)
           GROUP BY store_id ORDER BY SUM(amount) DESC LIMIT 1""",
        """SELECT store_id FROM inventory JOIN rental USING (inventory_id)
           GROUP BY store_id ORDER BY COUNT(*) DESC LIMIT 1""",
        # The built-in view names stores by city, e.g. "Woodridge,Australia".
        "SELECT store FROM sales_by_store ORDER BY total_sales DESC LIMIT 1",
        clarify_ok=True,
        top=True,
    ),
    one(
        "amb03-popular-category",
        "ambiguous",
        "What is the most popular film category?",
        f"""SELECT c.name {CATEGORY_REVENUE}
            GROUP BY c.category_id, c.name
            ORDER BY COUNT(*) DESC LIMIT 1""",
        f"""SELECT c.name {CATEGORY_REVENUE}
            GROUP BY c.category_id, c.name
            ORDER BY SUM(p.amount) DESC LIMIT 1""",
        clarify_ok=True,
        top=True,
    ),
]

# Eval report

Model `claude-haiku-5-5`, effort `medium`, 62 cases, 81s, $0.0340 total.

**Execution accuracy: 58/62 (94%)**

| Category | Passed | Avg steps | Retries |
|---|---|---|---|
| simple | 8/8 | 3.0 | 0 |
| join | 9/9 | 3.0 | 0 |
| aggregate | 9/10 | 3.0 | 0 |
| temporal | 6/6 | 3.0 | 0 |
| complex | 14/15 | 3.0 | 0 |
| edge | 5/5 | 3.0 | 0 |
| follow-up | 4/6 | 5.2 | 0 |
| ambiguous | 3/3 | 3.0 | 0 |

Asked a clarifying question in: none.

## Failures

### a02-top-rented-films (aggregate)
- **FAIL** What are the two most frequently rented films?
  - SQL: `SELECT f.film_id, f.title, COUNT(r.rental_id) AS rental_count
FROM rental r
JOIN inventory i ON i.inventory_id = r.inventory_id
JOIN film f ON f.film_id = i.film_id
GROUP BY f.film_id, f.title
ORDER BY rental_count DESC, f.title
LIMIT 5;`

### c08-customer-longest-rental-gap (complex)
- **FAIL** Which customer had the longest gap between two consecutive rental dates, and how many days was the gap?
  - SQL: `WITH g AS (
  SELECT customer_id,
         rental_date,
         LAG(rental_date) OVER (PARTITION BY customer_id ORDER BY rental_date) AS prev_date
  FROM rental
)
SELECT customer_id,
       prev_date AS previous_rental,
       rental_date AS next_rental,
       rental_date - prev_date AS gap_interval,
       EXTRACT(EPOCH FROM (rental_date - prev_date))/86400 AS gap_days
FROM g
WHERE prev_date IS NOT NULL
ORDER BY gap_days DESC
LIMIT 5;`

### fu03-filter-and-limit (follow-up)
- **FAIL** What are the two most rented films?
  - SQL: `SELECT f.film_id, f.title, COUNT(r.rental_id) AS rental_count
FROM rental r
JOIN inventory i ON i.inventory_id = r.inventory_id
JOIN film f ON f.film_id = i.film_id
GROUP BY f.film_id, f.title
ORDER BY rental_count DESC, f.title
LIMIT 5;`

### fu05-undo-and-change-metric (follow-up)
- **pass** Who are the top five customers by total payment amount?
  - SQL: `SELECT c.customer_id, c.first_name, c.last_name, SUM(p.amount) AS total_paid, COUNT(*) AS payment_count FROM payment p JOIN customer c ON c.customer_id = p.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY total_paid DESC, c.customer_id LIMIT 5`
- **FAIL** Only include customers associated with store 1.
  - SQL: `SELECT c.customer_id, c.first_name, c.last_name, c.store_id, SUM(p.amount) AS total_paid, COUNT(*) AS payment_count FROM payment p JOIN customer c ON c.customer_id = p.customer_id WHERE c.store_id = 1 GROUP BY c.customer_id, c.first_name, c.last_name, c.store_id ORDER BY total_paid DESC, c.customer_id LIMIT 10`

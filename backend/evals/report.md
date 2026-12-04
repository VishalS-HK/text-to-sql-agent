# Eval report

Model `claude-haiku-5-5`, effort `medium`, 62 cases, 76s, $0.0337 total.

**Execution accuracy: 61/62 (98%)**

| Category | Passed | Avg steps | Retries |
|---|---|---|---|
| simple | 8/8 | 3.0 | 0 |
| join | 9/9 | 3.1 | 0 |
| aggregate | 10/10 | 3.0 | 0 |
| temporal | 6/6 | 3.0 | 0 |
| complex | 15/15 | 3.0 | 0 |
| edge | 5/5 | 3.0 | 0 |
| follow-up | 5/6 | 5.7 | 0 |
| ambiguous | 3/3 | 3.0 | 0 |

Asked a clarifying question in: none.

## Failures

### fu03-filter-and-limit (follow-up)
- **FAIL** What are the two most rented films?
  - SQL: `SELECT f.title, COUNT(r.rental_id) AS rental_count
FROM rental r
JOIN inventory i ON i.inventory_id = r.inventory_id
JOIN film f ON f.film_id = i.film_id
GROUP BY f.film_id, f.title
ORDER BY rental_count DESC, f.title
LIMIT 5;`

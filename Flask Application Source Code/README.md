# Movie Magic

Movie ticket booking web app (Flask now; DynamoDB, SNS, EC2 and IAM in later milestones).

## Run locally
```
python -m venv venv
venv\Scripts\activate          (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env         (Mac/Linux: cp)   then set SECRET_KEY in .env
python app.py                  (http://127.0.0.1:5000)
```

## What is built (Milestone 1)
- Register, login, logout (hashed passwords, CSRF protection)
- Session timeout: logged out after 30 idle minutes, and always after 8 hours (`config.py`)
- Movie search by title, city and language, with Now Showing / Coming Soon tabs
- Showtimes for the next 7 days. Upcoming movies releasing within that week can be booked in advance
- Seat map with Standard / Premium / Recliner seats. Reserved seats are held for 5 minutes on a review page with a countdown; they must be confirmed in that time or they are released
- Price shows ticket price, GST (18%) and the total
- Booking history with search by ID and Upcoming / Past / Cancelled filter
- Login lock after 5 failed attempts, and a profile page (name and city)
- Cancel a ticket until 2 hours before the show (seats are freed)

## Structure
| File | Purpose |
|---|---|
| `app.py` | App setup, home page, error pages |
| `auth.py` | Register, login, logout, profile |
| `security.py` | Failed-login limit |
| `movies.py` | Movie search and movie details |
| `booking.py` | Seat selection, booking, booking history |
| `catalog.py` | Cities, theatres, showtimes, seat layout |
| `db.py` | Users and bookings (local JSON now, DynamoDB in Milestone 2) |
| `notifications.py` | Booking email (SNS in Milestone 3) |
| `movies.json` | The 18 movies (title, language, release, synopsis, link, poster) |
| `static/posters/` | Poster image for each movie |

## Changing movies or posters
Edit `movies.json`. To use a real poster, put the image in `static/posters/` and change that
movie's `"poster"` value (for example `"posters/pabbar.jpg"`). A movie counts as Coming Soon
while its `release_date` is in the future; `null` means it is already showing.

## Tests
`python -m unittest discover -s tests -v`

## Next milestones
- Milestone 2: replace the functions in `db.py` with boto3 DynamoDB calls (Users and Bookings tables).
  Use a conditional write per show+seat so two users cannot book the same seat.
- Milestone 3: send the confirmation email from `notifications.py` with SNS `publish`.

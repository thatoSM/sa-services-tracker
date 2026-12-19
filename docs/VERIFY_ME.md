# Phone numbers I could not verify

The site tells people to phone a utility when something is off. A wrong number sends someone to the wrong place at a bad moment, so this file lists every phone number the app uses or leaves empty because nobody has checked it against the utility's own website.

I could not open any of the sites below from my work environment (the network blocked them), so I have not seen a single number on an official page. The links are the main sites of each organisation. I have not clicked through to the contact pages, so the exact page may need a search on the site. Never trust a number from a search result, a forum or a social media post. Only a number on the organisation's own site, or printed on your own bill, counts.

## How to check one

1. Open the link in your browser.
2. Find the contact page, the "report a fault" page or the footer of a bill. Faults lines and general lines are often different numbers. We want the faults line.
3. Check that the number is for the right service (electricity or water, not rates or licences).
4. Tick the box and write the number and the date you checked it in the "What I saw" column.
5. Tell me the ticked list. I will make one small pull request that adds the numbers to `app/howto.py` and updates the tests. Do not edit the code yourself first, because two tests currently pin the empty list and the Eskom number.

## 1. The number that is already in the code

This is the only phone number the app already shows. It appears as a tap-to-call button on every electricity incident page.

| Done | What | Where it is in the code | Official source to check | What I saw |
|------|------|-------------------------|--------------------------|------------|
| [ ] | Eskom contact centre, currently `08600 37566` | `ESKOM_PHONE` in `app/howto.py`, shown by `app/templates/incident.html`, pinned by `tests/test_howto.py` | https://www.eskom.co.za (look for Contact us) | |

If the number on Eskom's site is different, tell me and I will change it right away. If it matches, tick it and nothing else changes.

Also check the sentence the app shows next to it: "If your area buys power from Eskom, phone the Eskom contact centre." Some areas buy power from the municipality instead, and the municipality's number is what you need there.

## 2. The numbers that are empty on purpose

`MUNICIPALITY_CONTACTS` in `app/howto.py` is empty. Each line is keyed by municipality and category. Until a line exists the page says "No checked number for this municipality yet."

The first two rows are the municipalities in the demo data (`app/seed.py`). The rest are the big metros people will most likely add next. Skip any you do not care about.

| Done | Municipality | Service | Official source to check | What I saw |
|------|--------------|---------|--------------------------|------------|
| [ ] | City of Johannesburg | electricity (City Power) | https://www.citypower.co.za and https://www.joburg.org.za | |
| [ ] | City of Johannesburg | water (Johannesburg Water) | https://www.johannesburgwater.co.za and https://www.joburg.org.za | |
| [ ] | City of Cape Town | electricity | https://www.capetown.gov.za | |
| [ ] | City of Cape Town | water | https://www.capetown.gov.za | |
| [ ] | City of Tshwane | electricity | https://www.tshwane.gov.za | |
| [ ] | City of Tshwane | water | https://www.tshwane.gov.za | |
| [ ] | City of Ekurhuleni | electricity | https://www.ekurhuleni.gov.za | |
| [ ] | City of Ekurhuleni | water | https://www.ekurhuleni.gov.za | |
| [ ] | eThekwini (Durban) | electricity | https://www.durban.gov.za | |
| [ ] | eThekwini (Durban) | water | https://www.durban.gov.za | |

Two warnings from me. First, the Johannesburg Water link is from memory and I could not open it, so if it fails, reach it from the joburg.org.za site. Second, the area name stored in the database must match the municipality text exactly (for example `City of Johannesburg`), because the lookup is an exact match. The demo data uses `City of Johannesburg` and `City of Cape Town`.

## 3. Rules I will follow when I add them

- A number goes in only after you tick its box and give me what you saw.
- One line per municipality and service, taken from the official page, not from this file.
- Each number gets a comment in the code with the source address and the word "checked", with no date in the code. The date stays in this file.
- Numbers you do not tick stay out. The page keeps saying "No checked number for this municipality yet."

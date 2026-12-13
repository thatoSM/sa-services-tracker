# Building a status tracker for South African services, and why I did not call it official

_Draft. Lines in [square brackets] are for me to fill in with my own story before I publish. Every measured number comes from the README's "Measured numbers" section, which comes from a CI run, and I say where._

## The problem

[Add: the moment I decided to build this. What was down, for how long, and what I could not find out.]

When the power, the water or a website goes down in South Africa, the answers I can find are scattered. The utility may say something. A status page may say something. My neighbours say something else. None of it is kept in one place, and none of it is kept afterwards, so nobody can ask the plain question: how often does this suburb lose power, and how long does it usually take to come back?

I built the SA Services Status Tracker to be that one place. It is a website with a map, a list of open incidents, a history for each incident, and a public API. I built it in stages: four planned weeks of foundation, database, frontend and tests, then a list of v1 pieces.

What it is not: it is not an official source. The website says "confirmed by N people" and never says "official". That choice shapes the rest of the design, so I come back to it below.

## Four things I wanted to be different

I picked four differences. I am not claiming no one else has them. These are the four decisions I made on purpose. For each one I say what the code does today and what is still only a plan.

### 1. Reports grouped into incidents, with confidence from different people

When someone reports a problem, it is grouped with other reports by service, suburb and time. The grouping uses PostGIS `ST_ClusterDBSCAN`: reports of one service within about 2 km of each other, with no gap longer than 6 hours, join one open incident, and a restored incident is never reopened. An incident does not become "confirmed" because someone wrote a nice sentence. The number on the page is the count of distinct verified accounts that moved the incident forward, shown as "confirmed by N people". A verified account is one whose owner used a sign-in link we emailed. There are no passwords. The page never says "official".

Next to that count the page shows a low, medium or high confidence level. Each verified person gets a weight: 0.2 for a new account, rising to 1.0 as the account gets older (full at 30 days) and as reports they made are later backed by others (full at 5). Ten brand-new accounts add up to 2.0, which is below the "high" line of 3.5, so a swarm of fresh accounts cannot look like a crowd. The words "confirmed by N people" stay a plain head count.

Two rules sit behind that number, and both are enforced in the database or in one function, not just in the page:

- One account can update an incident once. The database has a unique pair on incident and account, so even code that forgets to check cannot add a second update from the same account.
- Automatic checks are not people. When the poller reads a company's status page, it records that under a system account, and system accounts never count in "confirmed by N people".

What is not done: the 2 km and 6 hour limits are my guesses, and I have not tuned them on real reports. Outages that really are bigger than 2 km will split into more than one incident.

### 2. An estimate of when it will be fixed, from past outages

Open incidents show a typical time to fix: the median of past resolved incidents of that service, or of that category if the service has too little history. With fewer than three past incidents the page shows nothing rather than guessing. I used the median because one outage that lasted a week should not drag the number up. The page calls it "a guess from history, not a promise".

What is not done: this is a median and nothing smarter. A model that learns from the time of day, the weather or the utility is a later idea. There is no machine learning in the code today.

### 3. A repair-progress lifecycle, entered by people on the ground

I wanted something like the step-by-step repair updates a utility's own bot gives you (as I understand them: logged, fault finding, technicians fixing, restored), but kept by the public, so that one person's update helps the whole street.

What is built: an incident moves through five stages, reported, logged, fault finding, technicians fixing and restored, only forward, and only by a signed-in verified person. Each update can carry the utility's own reference number and say how the person knows (saw it themselves, a message from the utility, the utility's website). The history shows each step, what kind of account made it (resident, municipality or automatic check), the reference number and a note. Each incident page also has a "Has it been logged?" panel that lists the reference numbers people entered and gives steps for reporting the fault, with a tap-to-call link for the Eskom contact centre on electricity incidents. Municipality accounts can be marked by an admin.

What is not built, and I do not want to pretend it is:

- The stage names are my reading of how a utility's updates go, not a copy of any utility's system, and nothing checks a reference number with the utility.
- I have not put in municipality phone numbers, because I have not checked any. The list is empty until I do.
- An incident belongs to a service, which may sit in a suburb, and not to a street, so "one log serves the whole street" is the aim, not something I have shown.

### 4. A public record, an open API and a light page

Each suburb has a reliability record for the last 90 days: how many confirmed incidents, how much downtime, the longest outage and an uptime percentage. Overlapping outages are merged so the same hour is not counted twice. Each municipality has a scorecard: how many confirmed incidents got a response from a municipality account, how fast, and how many were fixed.

Two guards matter here:

- Only incidents that someone confirmed count. An incident that is merely "reported" could be one fake report, and one fake report must not be able to damage a suburb's record.
- The scorecard says plainly that many municipalities do not use the site, so a low response rate may mean "not on the site", not "not working". Medians need at least three incidents, otherwise the page says "not enough data".

Everything under `/api` is public, needs no key, and can be read from any website, with GET only and no cookies. There is also a plain `/lite` page with no map, no scripts and no stylesheet, for people on slow or costly data.

I will only say what I measured. In the CI benchmark (3000 made-up incidents, a GitHub Actions runner, no network), the `/lite` page is 21,720 bytes. The home page's HTML is 43,073 bytes, and it also needs 162,358 bytes of Leaflet, plus map tiles from OpenStreetMap that I did not measure. So the lite page is lighter, but with thousands of open incidents it is not tiny, because it lists all of them. I would add paging to it.

## How `advance_stage` works

An incident has five stages: reported, logged, fault finding, technicians fixing, restored. The rule I wanted is that the stage only ever moves forward, and that the history of how it moved can never disagree with the stage.

So there is exactly one function that changes a stage, `advance_stage()`. In one database transaction it:

1. checks that the account exists and is verified,
2. checks that the new stage is later than the current one,
3. checks the note is not too long and the account has not updated too many incidents this hour,
4. checks the optional utility reference number looks like a reference number and that the source is one of the allowed ones,
5. changes the incident and adds an `IncidentUpdate` row recording who moved it from which stage to which, with the reference number and source.

If any step fails, nothing is saved. If it reaches restored, it also records when the incident ended, which the restoration estimate and the reliability record both depend on. The website's buttons call this function, and so does the poller. Nothing else is allowed to write a stage.

A stage may skip ahead, for example from reported straight to technicians fixing, because a crew can be working on something no one confirmed. It can never go back.

## How confidence resists fake reports

I assumed someone will try to fake an outage, and I wanted the cheap attacks to fail:

- Making many accounts is limited by email verification, and by limits on how many sign-in links one email or one IP address can ask for in an hour.
- Reporting is limited per account (5 an hour, 20 a day), per IP address (10 an hour), and to one report per account per service every 30 minutes. IP addresses are stored hashed. Reports must fall inside a box around South Africa.
- A report alone does not raise confidence. Only a verified account moving the stage does, once, and a new account counts for less than an older one with a record of reports others backed up.
- Unconfirmed incidents are left out of the reliability record and the scorecard.

These are speed bumps, not a wall. A determined person with many real email addresses can still create many accounts. I would rather say that than pretend otherwise.

## What I measured

On a GitHub Actions runner, in-process with the real database, 200 requests per page, p95 is about 33 ms for the home page, about 16 ms for one incident page, about 68 ms for `/api/areas` and about 79 ms for `/municipalities`. These are slower than my first run (the home page was about 12 ms), because incidents now carry a trust-weighted confidence and area grouping, and I have not yet looked for ways to speed that up. That excludes network time, so real visitors will wait longer. The test suite has 211 passing tests and 88.4% line coverage of the `app/` folder. These come from one run, on one kind of machine, with made-up data. I have not run this with real users.

## What is not done

I want this section to be honest, because it is the part people skip.

- The AWS Terraform has been written and checked with `terraform validate` in CI, but never applied. I have not run the site on AWS. There is no https and no database backup in that design.
- Street-level incidents, checking reference numbers with the utility, checked municipality phone numbers and any machine-learning estimate are all planned, not built.
- The EskomSePush client is written against the 3.1 API (with a cache and a 50 credits a day budget) and tested only with fake responses, because I have not used a real token. Its credit count lives in memory, so a restart forgets it. The Neon database is not connected yet. Tests run on a PostGIS container.
- Sign-in emails go through Brevo's web API (or SMTP) when a key is set in `.env`. That path is tested only with fake responses, because I have not used a real key yet. Without a key the link prints in the console, which is fine for me and useless for anyone else.
- The Docker image size and the monthly AWS cost are still blank in the README because I have not measured them.

## What I would do next

1. Speed up `/api/areas`. It is the slowest endpoint because it works out each area's record one at a time. One grouped query should fix it.
2. Tune the 2 km and 6 hour clustering limits and the trust weights on real reports, and fill in checked municipality phone numbers.
3. Make resolving harder. Right now one verified account can move an incident to restored. I would require a municipality account, or several people, before an incident can be marked restored.
4. Handle the proxy problem. The per-IP limits use the address the app sees. Behind a load balancer that would be the balancer's address, and everyone would share one limit. I would read the forwarded address, and only from a proxy I trust.
5. Page the lite page and bound its size.
6. Put it on AWS for real, with https and backups, and measure the cost for a month before I write a number down.
7. [Add: what I want to learn from running it with real people.]

[Add: a closing paragraph in my own words about what I learned building it.]

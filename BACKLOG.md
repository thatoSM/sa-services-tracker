# Backlog: things that cost money

The tracker runs on free plans only. Anything that costs money is parked here with what it costs and
what you would gain. Nothing on this page is bought, switched on or needed for launch.
I did not read any price page for this file. The domain figure comes from the older guides and every
other price is **unverified**: look at the price page yourself before paying anything. Prices change,
and they are in US dollars, so the rand cost moves with the exchange rate.

| Item | Cost | What you gain | When it is worth it |
|---|---|---|---|
| Own domain name (for example from Cloudflare Registrar) | "starting at $7.85", per year unverified | an address people can remember and a short sign-in link | when real users ask for it |
| Always-on site (Render paid instance) | unverified, check render.com/pricing | no one-minute wake-up after 15 idle minutes, and the status-page poller can run all day | when users complain about the first load or you need the poller on |
| Paid Neon plan | unverified, check neon.com/pricing | more than 1 GB, longer restore history, no sleeping database | when the database nears 1 GB or you want backups you control |
| Paid EskomSePush plan | unverified, ESP's own pricing page could not be opened | more than 50 credits a day, so more areas refreshed | when the free budget runs out before the day ends |
| Brevo paid plan | unverified, check brevo.com/pricing | more than 300 emails a day, no Brevo footer | when more than a few hundred people sign in per day |
| AWS route after the free credit ends | roughly 15 to 25 US dollars a month, unverified | a server you control, Terraform-managed | only if you leave Render, and set the $1 budget first |
| https on the AWS route (domain plus a load balancer or proxy) | load balancers are charged by the hour, unverified | safe sign-in links on AWS | before any real user on AWS. Render has free https already |
| Database backups of your own | depends on storage, small | restore after a mistake | before the data matters |
| Uptime monitoring or error reports (hosted services) | most have free plans, paid ones unverified | you hear about a crash before users do | after launch, start with a free plan |

The free alternatives already in the project: Render and Neon free plans (`LAUNCH.md`), Brevo free
plan, the free https that `onrender.com` includes, and the $1 budget alert in `DEPLOY.md`.

# V2 backlog

**v2, do NOT build before v1 is deployed.** Nothing on this page is planned work yet. It is a parking
place so the ideas are not lost. The kill and scope rule stands: v1 ships first, with real users,
and only then does anything here get looked at.

## 1. Offline mesh reporting

**Idea.** When the power or the mobile network is down, people cannot report the outage, which is
exactly when reports matter most. On Android, use Nearby Connections (Bluetooth and Wi-Fi Direct)
so a report hops from phone to phone until one phone has signal, then that phone syncs it to the API.

**Reference.** Briar is an open source messenger that already syncs over Bluetooth and Wi-Fi without
internet. Read how it handles this before designing anything.

**Open questions (none answered yet).**

- Dedupe on sync: the same report may arrive from many phones. How do we recognise it as one report?
- Anti-fake trust with offline reports: confidence today is the number of distinct verified accounts.
  An offline report cannot be checked at the time it is made. How does it count, and when?
- One account per report: the unique (incident_id, user_id) rule on IncidentUpdate must still hold
  when reports arrive late and out of order, and stages must still only move forward through
  `advance_stage()`.
- A relaying phone must not be able to change or forge a report it carries (signing is one option).
- Timestamps: a phone's clock may be wrong, and a report may be hours old when it syncs.

## 2. Data-free lite page

**Idea.** A very small status page that people can open without using mobile data, through a
zero-rating platform in the style of #datafree.

**Condition.** Only once there are real users. Zero-rating needs a real audience, and the
requirements of the platform must be checked at that time. They have not been researched yet.

**Open questions.**

- What the platform requires (size limits, no external requests, approval process).
- Which parts of v1 fit in a page with no map tiles and no scripts from other sites.

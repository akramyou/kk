# Legal & Ethics

## Internet-only
No offline map or data packages are bundled. The app requires a live internet
connection. Map tiles are fetched live from OpenStreetMap; data is queried live
from OpenStreetMap, Overture Maps, and (optionally) scraped live from Google
Maps.

## OpenStreetMap (ODbL)
OpenStreetMap data is © OpenStreetMap contributors, licensed under the Open
Database License (ODbL). Follow https://www.openstreetmap.org/copyright.
Nominatim usage policy requires a valid `User-Agent` and ≤1 request/second; we
comply. Overpass is queried politely per tile with backoff.

## Overture Maps
Overture Maps Foundation data is openly licensed (per-dataset). We query the
public release over the internet. See https://overturemaps.org.

## Google Maps scraping — read this
Scraping Google Maps **may violate Google's Terms of Service**. This feature is
provided for lawful, public, responsible use at your own risk. We:

- read **only publicly visible** results;
- **do not** bypass authentication, login, paywalls, robots-blocking, CAPTCHA,
  rate limits, or other access controls;
- apply **polite rate limiting** and retry/backoff;
- collect only what a normal user can see;
- do not store or transmit any credentials.

You are responsible for complying with applicable laws (incl. computer-access,
data-protection such as GDPR, and terms-of-service) in your jurisdiction.
**Prefer open data (OSM/Overture).** If Google blocks automated access, we stop
and report honestly — we do not escalate to evade blocking.

## Reference
Clean re-implementation inspired by MIT-licensed
https://github.com/gosom/google-maps-scraper. No verbatim copying.

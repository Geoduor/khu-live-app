# KHU Live in the Google Play Store

What gets into the store is a small Android app that opens khulive.co.ke on the whole screen, in the phone's own Chrome (Google calls it a "Trusted Web Activity"). So every change to the website is in the app at once. A new upload is only needed for a new icon or name, and about once a year, when Google asks for a newer version of Android.

Written on 29 December 2026. Google changes its forms now and then: when a question looks different, the answer below still says what is true about the app.

## In this order

| | What | Who | Takes |
|---|---|---|---|
| 1 | A letter from the Kenya Hockey Union that allows the name and the logo | Geofry, KHU's board | days |
| 2 | The developer account | Geofry (ID card, bank card, his Android phone) | 25 dollars once; Google checks the ID in a few days |
| 3 | The Android package | on a computer, at pwabuilder.com | 10 minutes |
| 4 | The app in the Play Console: texts, pictures, forms (below) | on a computer | 1 hour |
| 5 | `assetlinks.json` on the website | a pull request, once Google has shown the fingerprint | 10 minutes |
| 6 | The test: at least 12 people for 14 days in a row | Geofry and the testers | 14 days |
| 7 | Asking for the release | Geofry | about a week at Google |

## 1. The Union's permission

The app carries the letters "KHU" in its name and the flag with the player as its icon. Google takes apps down whose name or icon makes people think that they come from somebody else, and it does not want other people's logos in the store without permission. "Unofficial" in the text does not help against that. The board approved the app in October 2026: ask it for a signed letter on the Union's paper. Google wants to see such a permission before the app is sent for review: <https://support.google.com/googleplay/android-developer/answer/6320428> (contact the Google Play team).

Without the letter: another name and another icon in the store.

## 2. The developer account

<https://play.google.com/console/signup>, as **yourself** (personal account).

- Name that people see: `Geofry Oduor`
- E-mail that people see: the one on the app's privacy page
- A personal account must run the test in step 6. An organisation needs a registered business and a D-U-N-S number, but no test.

## 3. The package

On a computer: <https://www.pwabuilder.com/reportcard?site=https://khulive.co.ke> → *Package For Stores* → *Google Play: Generate Package* → *All Settings*. PWABuilder takes the names, colours and icons from our manifest (looked at on 29 December 2026: no errors, "ready for packaging"). To change or check:

| Field | Value |
|---|---|
| Package ID | `ke.co.khulive.app` instead of `ke.co.khulive.twa` (can never be changed later) |
| App name, Short name | `KHU Live` |
| Host, Start URL | `khulive.co.ke`, `/` |
| Version, Version code | `1.0.0.0`, `1` (each later upload: the next number) |
| Display mode | Standalone |
| Notification delegation | on (match alerts) |
| Location delegation, Google Play billing | off (the shop sells things, not digital goods) |
| Signing key | New. Key alias `khulive`, full name `Geofry Oduor`, organization `KHU Live`, organizational unit `App`, country code `KE` |
| Fallback behavior | Custom Tabs |

Then *Download Package*. If the Play Console says that the package must be made for a newer Android version, make it with Google's own tool instead: `npx @bubblewrap/cli init --manifest=https://khulive.co.ke/manifest.json`, with the same values.

The zip holds `KHU Live.aab` (for the Play Console), an `.apk` (to try it on a phone) and **`signing.keystore` with `signing-key-info.txt`**. Without these two there is no update later. Keep them in two safe places. Never in this repository (it is public; `.gitignore` leaves them out), never on WhatsApp.

## 4. The Play Console

*Create app*: `KHU Live: Kenya hockey scores`, English (United Kingdom), App, Free.

### The store page

- **App name** (30 letters at most): `KHU Live: Kenya hockey scores`
- **Short description** (80 at most): `Unofficial fan app: Kenya hockey scores, fixtures, results and league tables`
- **Icon**: `frontend/khu-frontend/public/icon-512.png`
- **Feature graphic**: `docs/google-play/feature-graphic.jpg`
- **Phone screenshots**: `docs/google-play/screen-1-home.jpg` to `screen-8-fixtures.jpg`. The clubs' crests are left out on purpose: they belong to the clubs.
- **Category**: Sports. **Website**: `https://khulive.co.ke`. **Privacy policy**: `https://khulive.co.ke/privacy.html`
- **Full description**:

```text
KHU Live is a free fan app for field hockey in Kenya: the scores, fixtures, results and tables of the eight leagues of the Kenya Hockey Union, for men and women.

IN THE APP
• Results and fixtures of the Premier League, the Super League and the four zones of the National League
• The tables, with form, top scorers and cards
• A page for every game: goals, cards and the earlier meetings of the two clubs, where they are known
• Pages for clubs and players, with past seasons
• Kenya's national teams: tournaments, records and the world ranking
• Highlights, weekend round-ups and news

FOR YOUR CLUB
• Alerts for the goals and results of the clubs and players you follow
• Directions to the ground, and games in your phone's calendar
• What if? Pick the results that are left to play and see the table
• Fantasy hockey: pick eleven players, and they score points for you in the real games
• Predict the scores with your friends. These are games for fun, without money or prizes

GOOD TO KNOW
KHU Live is an independent fan app and not the official app of the Kenya Hockey Union. The results come from the Union's website kenyahockeyunion.org, from the International Hockey Federation and from people at the grounds. You need no account.
```

### The forms (*App content*)

| Form | Answer |
|---|---|
| Privacy policy | `https://khulive.co.ke/privacy.html` |
| App access | Everything can be used without a login |
| Ads | **Yes**, the app contains ads (Google AdSense on the website, only after the reader has agreed) |
| Content rating | *All other app types*. No violence, sex, bad language, drugs or gambling. Users can interact: **yes** (friends in a group see each other's names, predictions and fantasy teams). Location is not shared, nothing digital is sold |
| Target audience | 13 to 15, 16 to 17, 18 and over. Not made for children |
| News app, government app, health app | No |
| Financial features | None |
| Advertising ID | No (the Android package does not use it) |

### Data safety

- Does the app collect or share data? **Yes.** Encrypted on the way? **Yes.** Accounts? **None.** Can people ask for deletion? **Yes** (by e-mail; predictions and fantasy teams also in the app).
- None of it is required to use the app: mark everything as *optional*.

| Kind of data | What it is here | For |
|---|---|---|
| Personal info → Name | The name somebody gives himself in a group of friends | App functionality |
| App activity → App interactions | Which screens are opened (Google Analytics only after "Accept") | Analytics |
| App activity → Other user-generated content | Predictions, fantasy teams, votes, the names of groups | App functionality |
| Device or other IDs | The address for alerts; Google's cookies after "Accept" (**shared** with Google) | App functionality, analytics, advertising |
| Location → Approximate location | Google works out the region from the internet address, after "Accept" (**shared** with Google) | Analytics, advertising |

When the shop opens, add name, address, phone number and purchase history (for *App functionality*).

## 5. The website vouches for the app

After the first upload Google signs the app with a key of its own. In the Play Console under *Test and release → App integrity → App signing* stands its **SHA-256 certificate fingerprint**. It is no secret. It goes into `frontend/khu-frontend/public/.well-known/assetlinks.json`, together with the fingerprint from `signing-key-info.txt` (for the `.apk` from step 3):

```json
[
  {
    "relation": ["delegate_permission/common.handle_all_urls"],
    "target": {
      "namespace": "android_app",
      "package_name": "ke.co.khulive.app",
      "sha256_cert_fingerprints": ["<App signing key>", "<Upload key>"]
    }
  }
]
```

Until it is there, the app shows the browser's address bar at the top, and Google counts that as a mistake.

## 6. The test

*Test and release → Closed testing*: upload the `.aab`, add the testers, send the release for review, and then send the testers the link that the Play Console shows.

- At least **12 people** must have joined **for 14 days in a row**. Ask 20, because some leave, and for somebody who leaves and comes back the 14 days begin again.
- Each needs an Android phone and the Gmail address that is used in its Play Store.
- They should really use the app, on several days: Google looks at that.

A message for the testers:

```text
KHU Live is coming to the Google Play Store, and I need 20 people with an Android phone to test it for two weeks. It is free.

1. Send me the Gmail address of your Play Store.
2. I send you a link. Tap "Become a tester", then install the app from the Play Store.
3. Keep it for 14 days and open it on a few of them: look at the table, follow your club, switch the alerts on.
4. Tell me what does not work.
```

## 7. Asking for the release

After the 14 days *Apply for production* appears on the Dashboard. Google asks how easy it was to find testers, how much they used the app and what they said; who the app is for and what it gives them; what was changed because of the test. So keep notes during the test. The answer usually comes within seven days. When the app is out, put a "Google Play" button on `install.html`.

## Sources

- Test for personal accounts: <https://support.google.com/googleplay/android-developer/answer/14151465>
- Pictures: <https://support.google.com/googleplay/android-developer/answer/9866151>
- Impersonation: <https://support.google.com/googleplay/android-developer/answer/9888374>; logos and names of others, and permission for them: <https://support.google.com/googleplay/android-developer/answer/9888072>
- AdSense in such an app: allowed, see "Web content viewing frames for apps" in <https://support.google.com/adsense/answer/48182>

# Public Chargers for Home Assistant

<img src="custom_components/public_chargers/brand/icon.png" alt="Public Chargers icon" width="96" align="right">

See which public chargers near your home (or near you) are free right now, follow the ones you use, and get a
message on your phone when a followed charger has a free point.

The live data comes from **DOT-NL**, the open data platform of NDW (Nationaal Dataportaal Wegverkeer) for public
charging points in the **Netherlands**. Operators must report a change of status within a minute. No account or key is
needed. The data is open data under CC0; this integration is not made by or linked to NDW.

## What you get

For every **place** you add (your home, another zone, or a person or phone with GPS):

| Entity | What it shows |
| --- | --- |
| `sensor.<place>_free_chargers_nearby` | How many chargers within the radius have a free point. The attributes list the chargers, the closest first (address, operator, free and total points, plugs, power, distance, last change). |
| `sensor.<place>_nearest_free_charger` | The address of the nearest charger with a free point, with its distance. |

For every charger you **follow** (a device of its own):

| Entity | What it shows |
| --- | --- |
| `sensor.<address>_free_points` | How many points are free now (with long-term statistics, so you can see when it is usually free). |
| `binary_sensor.<address>_free` | On while a point is free. It has the place of the charger, so a map card can show it. |
| `switch.<address>_notify_when_free` | On: you get a message when the charger is free. |

Only points with the plugs you chose count; Type 2 and CCS are chosen by default. A charger you follow counts all its
points when none has one of the chosen plugs.

## The card

The integration brings its own card; no resource has to be added. Add it to a dashboard:

```yaml
type: custom:public-chargers-card
```

It shows the chargers you follow and the chargers nearby, each with how many points are free, the plugs, power,
distance and operator. Tap the star to follow a charger, the bell to get a message when it is free, and the route
button to navigate there. "Only free" hides the chargers without a free point.

On top is a small map: your place with the radius, and a dot for every charger with the number of free points (green:
free, red: all in use, grey: unknown; a ring for the chargers you follow). Tap a dot to see that charger right under
the map, with its buttons. The map is Home Assistant's own (the one the map card uses, with its tiles); on a version of
Home Assistant without it, the card shows no map.

A charger that is in use shows since when ("in use since 17:06", from the last change DOT-NL reports). While it runs,
the integration also learns when each charger is usually free, per hour of the day, weekdays and weekends apart. After
a few days of watching, a charger in use says "usually free again around 21:00", and a free charger that is often taken
at this hour says so too. Until then a followed charger says it is still learning.

With more than one place (for example home and your car), buttons under the title switch between them; the place
chosen in `entry_id` (or else home) comes first.

| Option | Default | |
| --- | --- | --- |
| `title` | Chargers | Empty hides it. |
| `max_items` | 8 | Chargers nearby before "Show more". |
| `only_free` | false | Start with only the free chargers nearby. |
| `maps` | google | `google` or `apple`: the app the route opens in. |
| `show_followed`, `show_nearby` | true | The two parts of the card. |
| `show_map` | true | The map. |
| `map_height` | 180 | Height of the map in pixels (120 to 400). |
| `entry_id` | | The place shown first, when there are several. |
| `show_places` | true | With several places, the buttons to switch between them. |

## Messages

Choose your phones (with the Home Assistant app) in the options. When the alert of a followed charger is on and the
charger has a free point, you get a message like:

> **Charger free**
> Teststraat 12: 1 of 2 free (Type 2 · 11 kW). Test Energy, 350 m from Home.

with a **Navigate** button that starts the route in Google Maps or Apple Maps. When the charger is free already when
you switch the alert on, the message comes right away.

By default the alert switches itself off after the message, so you get one message each time you ask. With **Keep the
alert on after a message** you get a message every time the charger becomes free again.

Every message also fires the event `public_chargers_charger_free` (with `charger_id`, `address`, `available`,
`total`, `distance` and `config_entry_id`), for your own automations, also without phones chosen.

### With your car

In the options, under **Car**, you can choose sensors of your car (from any car integration):

- **Battery** and **Only when the battery is below** (40% by default): the free-charger messages wait until the
  battery is below that level. The alert stays on meanwhile, so the message comes as soon as both are true. An unknown
  battery does not hold a message back.
- **Plugged in**: a plug or charging sensor. While it is on, no free-charger messages come.
- **Where the car is**: its tracker. When the place is a zone (like home) and the car arrives there with the battery
  below the level, you get the nearest free charger (a followed one first) about a minute later:

> **Battery 22%**
> Free charger: Teststraat 12, 1 of 2 free (Type 2 · 11 kW), 350 m from Home.

with a **Navigate** button, or that nothing is free within the radius. It also fires the event
`public_chargers_arrival` (with `battery`, `charger_id`, `address`, `available`, `total`, `distance` and
`config_entry_id`). Arriving again within half an hour gives no second message.

To see the chargers around the car itself wherever it is parked, add a second place with the car's tracker.

## Installation

1. Add this repository as a custom repository (type Integration) in the Marketplace (HACS), install Public Chargers
   and restart Home Assistant. Or copy `custom_components/public_chargers` into your configuration folder.
2. Go to **Settings > Devices & services > Add integration > Public Chargers**.
3. Choose the place (home by default) and the radius.
4. Follow chargers with the star in the card, or in the options.

## Options

- **Radius** (100 to 3000 m) around the place.
- **Plugs**: which plugs count. Empty is every plug.
- **Minimum power** in kW, for example 50 for fast chargers only.
- **Chargers you follow**: at most 10 per place.
- **Update the chargers nearby every** 5 minutes, and **the chargers you follow every** minute (both can be changed).
- **Keep the alert on after a message**, **Navigate with** Google Maps or Apple Maps, the phones, and the dashboard
  path to open when you tap the message.
- **Car** (folded away): battery, the level below which messages come, plug sensor and tracker. See above.

## Actions

| Action | |
| --- | --- |
| `public_chargers.follow` | Follow a charger from the list nearby (`charger_id`). |
| `public_chargers.unfollow` | Stop following a charger. |
| `public_chargers.set_alert` | Switch the alert of a followed charger on or off (`on`). |
| `public_chargers.refresh` | Fetch the chargers nearby and the followed chargers now. |

Each takes an optional `config_entry_id` when there is more than one place.

## Good to know

- The data is as good as what the operators report. Some report late or not at all; when a charger has not changed for
  a week, the card says how long ago its last news was. Nearly all large operators in the Netherlands are connected.
- Free means free right now. Someone else may take the point before you get there.
- Privacy: to find the chargers, the integration asks DOT-NL for the chargers in a box around your place (as big as
  the radius) every few minutes, and in small boxes around the chargers you follow. Nothing else about you is sent;
  the requests carry only the name of this integration. The map in the card loads its tiles the way Home Assistant's
  map card does. A place that follows a person or a car sends the box around where they are.
- What is learned about when chargers are free stays in Home Assistant (in `.storage`, written at most every half
  hour), for at most 60 chargers per place; a charger not seen for 60 days is forgotten.
- DOT-NL sends about half a kilobyte per charger, without compression. A radius of 1 km in a city is roughly 50 to
  200 kB every 5 minutes.

## Development

```
python tests/test_models.py            # the logic, without Home Assistant
pip install -r requirements_test.txt
python -m pytest tests -q              # in a real Home Assistant (Linux)
```

`tests/card-preview.html` shows the card with made-up data: serve the repository folder and open it in a browser.

## License

MIT, see [LICENSE](LICENSE). The data: NDW DOT-NL, CC0 1.0.

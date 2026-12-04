# Distributori Carburanti Italia for Home Assistant

[![Reliability Rating](https://sonarcloud.io/api/project_badges/measure?project=lnx85_osservaprezzi&metric=reliability_rating)](https://sonarcloud.io/dashboard?id=lnx85_osservaprezzi) [![Security Rating](https://sonarcloud.io/api/project_badges/measure?project=lnx85_osservaprezzi&metric=security_rating)](https://sonarcloud.io/dashboard?id=lnx85_osservaprezzi) [![Maintainability Rating](https://sonarcloud.io/api/project_badges/measure?project=lnx85_osservaprezzi&metric=sqale_rating)](https://sonarcloud.io/dashboard?id=lnx85_osservaprezzi) [![Lines of Code](https://sonarcloud.io/api/project_badges/measure?project=lnx85_osservaprezzi&metric=ncloc)](https://sonarcloud.io/dashboard?id=lnx85_osservaprezzi) [![Coverage](https://sonarcloud.io/api/project_badges/measure?project=lnx85_osservaprezzi&metric=coverage)](https://sonarcloud.io/dashboard?id=lnx85_osservaprezzi)

Please report any [issues](https://github.com/lnx85/osservaprezzi/issues) and feel free to raise [pull requests](https://github.com/lnx85/osservaprezzi/pulls).

[![BuyMeCoffee](https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://www.buymeacoffee.com/lnx85)

This Home Assistant integration shows the fuel prices of Italian service stations. The data comes from [Osservaprezzi Carburanti](https://carburanti.mise.gov.it/ospzSearch/), through the [osservaprezzi](https://github.com/lnx85/osservaprezzi.py) library.

It also includes a dashboard card:

![Dashboard card](docs/images/card.png)

## Installation

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge)](https://github.com/hacs/integration)

You need Home Assistant 2026.8 or later.

### Marketplace or HACS

Home Assistant 2026.11 and later include the Marketplace, which replaces HACS. The button opens the right one for your version.

[![Open your Home Assistant instance and open a repository in the Marketplace or in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lnx85&repository=osservaprezzi&category=integration)

With the Marketplace:

1. Click the button above, or go to Settings / Marketplace, select "Add from link" and enter `https://github.com/lnx85/osservaprezzi`. Home Assistant asks you to connect a GitHub account.
2. Select "Install": the setup starts without a restart.

With HACS, on Home Assistant 2026.10 or earlier:

1. Click the button above, or add `https://github.com/lnx85/osservaprezzi` to HACS as a custom repository of type "Integration".
2. Download the integration.
3. Restart Home Assistant.

### Manual

Copy the `custom_components/osservaprezzi` folder into the `custom_components` folder of your Home Assistant configuration, then restart.

## Configuration

[![Add Integration to your Home Assistant instance.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=osservaprezzi)

Go to Settings / Devices & services, press "Add integration" and choose "Distributori Carburanti Italia". There are four ways to find a station:

- **Search near a zone**: choose a zone, a radius of up to 50 km and, if you want, a fuel. Then pick a station from the list, sorted by distance.
- **Search on the map**: choose a point and a radius of up to 50 km. From Home Assistant 2026.12 the map also has an address search, which sends the address to OpenStreetMap.
- **Search by municipality or province**: enter a municipality, such as Milano, or a province code, such as MI. If there are too many stations, add a word of the address or of the name.
- **Enter the station ID**: use the number that identifies the station on Osservaprezzi Carburanti.

Up to 10 km the search uses the zone search of the service, which also shows the prices. Beyond 10 km, and in the search by municipality or province, the stations come from the [official registry](https://www.mimit.gov.it/it/open-data/elenco-dataset/carburanti-prezzi-praticati-e-anagrafica-degli-impianti) of the Ministry: it has no prices, so the fuel cannot be chosen. The list shows at most the 300 closest stations. A few stations have wrong coordinates in the registry.

A station added by its ID gets its position from the registry after it is set up.

Before saving you can change the name of the station. Repeat these steps for each station you want to add.

### Options

| Option | Meaning | Default |
|---|---|---|
| Update interval | Minutes between two updates, from 15 to 1440 | 60 |
| Update times | Times such as 08:30, in the time zone of Home Assistant: if you enter any, the prices are updated only then and the interval is ignored | none |
| Fuels to track | Fuels that get a sensor; the sensors of the others are removed | all |

## Entities

Each station is a device with these entities:

| Entity | Content |
|---|---|
| One sensor per fuel | Price, separate for self-service and served; attributes include the date of the price |
| Address | Address; attributes include brand, company, phone, website and services |
| Today's opening hours | Opening hours of the day; attributes hold the whole week |
| Opening status | Open or closed now; only for stations that publish their hours |
| Next change | When the station opens or closes next; only for stations that publish their hours |
| One sensor per service | Services such as ATM or car wash; disabled by default |
| Logo | Image with the brand logo |
| Refresh prices | Button that updates the prices now |

- If a station starts selling a new fuel, its sensor is added automatically. If it stops selling a fuel, the sensor becomes unavailable.
- If the service does not respond, the last prices are kept for up to 7 days, even after a restart.
- Many stations do not publish their opening hours: today's opening hours are then unknown.
- Opening hours are in Italian time. Public holidays are not taken into account.
- If the `self_always_open` attribute of the opening status is true, the hours only concern the served pumps: self-service is always available.
- The coordinates come from the search, or from the official registry for stations added by their ID. A few stations have no coordinates.

### Price history

The price sensors also have these attributes. The history starts when the station is added, so the 30-day values need some time to become meaningful.

| Attribute | Content |
|---|---|
| `previous_price`, `price_delta` | Price before the last change, and the difference |
| `price_direction` | `up` or `down` |
| `price_changed_at` | When the integration noticed the change |
| `min_30d`, `max_30d`, `avg_30d` | Lowest, highest and average price in the last 30 days |
| `price_is_stale` | The station reported the price more than 7 days ago |
| `from_cache` | The service does not respond and this is the last known price |

### Comparison among your stations

When two or more of your stations sell the same fuel, with the same service, its price sensors also have these attributes. Prices older than 7 days are left out.

| Attribute | Meaning |
|---|---|
| `rank` | Position of this station, from the cheapest (1) |
| `stations_compared` | How many stations were compared |
| `lowest_price` | The lowest price |
| `lowest_station` | The station with the lowest price |
| `average_price` | The average price |

## Problems and diagnostics

- If the service no longer finds a station for more than a day, a repair appears in Settings / Repairs: you can remove the station from there. It goes away by itself if the station comes back.
- The diagnostics of a station (in its menu, "Download diagnostics") hide the coordinates and the name you gave the station.

## Actions

| Action | What it does |
|---|---|
| `osservaprezzi.compare_stations` | Returns your stations sorted by the price of a fuel, the lowest first. Fields: `fuel`, the name of the fuel such as Benzina, and `mode`: `any`, `self` or `served` |
| `osservaprezzi.refresh_prices` | Updates the prices of the chosen stations now (`device_id`), or of all of them |

```yaml
action: osservaprezzi.compare_stations
data:
  fuel: Benzina
  mode: self
response_variable: comparison
```

## Event

When a price changes, the integration fires the `osservaprezzi_price_changed` event, with `station`, `station_id`, `device_id`, `entity_id`, `fuel`, `fuel_id`, `is_self`, `previous_price`, `price` and `delta`. The fuels that are not tracked do not fire it.

## Blueprints

| Blueprint | What it does | Import |
|---|---|---|
| Fuel price drop | Runs your actions when a price drops, for the chosen stations and fuel | [![Import the blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flnx85%2Fosservaprezzi%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fosservaprezzi%2Fprice_drop.yaml) |
| Cheapest fuel station | Every day at the chosen time, finds your cheapest station for a fuel | [![Import the blueprint.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flnx85%2Fosservaprezzi%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fosservaprezzi%2Fcheapest_station.yaml) |

## Dashboard card

The "Distributori Carburanti Italia" card is loaded together with the integration, so there is nothing else to install. You can set it up in the visual editor or in YAML:

```yaml
type: custom:osservaprezzi-card
device: 0123456789abcdef0123456789abcdef
fuels:
  - sensor.my_station_benzina_self
  - sensor.my_station_gasolio_self
show_logo: true
show_name: true
show_address: true
show_status: true
show_trend: true
show_rank: true
```

| Option | Meaning | Default |
|---|---|---|
| `device` | ID of the station device | required |
| `fuels` | Price sensors to show, in this order | all |
| `show_logo` | Show the logo | `true` |
| `show_name` | Show the name | `true` |
| `show_address` | Show the address | `true` |
| `show_status` | Show whether the station is open and when that changes | `true` |
| `show_trend` | Show an arrow for the last price change and a clock for old prices | `true` |
| `show_rank` | Show the position among your stations, green for the cheapest | `true` |

## Development

You need Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/isort . && .venv/bin/black .
```

To try the integration in a local Home Assistant, on port 8123:

```bash
mkdir -p config
ln -s ../custom_components config/custom_components
.venv/bin/python -m homeassistant -c config
```

Work on the `dev` branch, or on a branch created from it, and open a pull request. The `main` branch accepts changes only through pull requests that pass all the checks.

## Thanks

My heartfelt thanks to:

- All the users who have given useful feedback and contributed code!

## License

Released under the [MIT license](LICENSE.md).

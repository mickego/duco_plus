# Duco Plus för Home Assistant

Komplett integration för Duco-ventilation (DucoBox Silent, Focus, Energy) med eget **dashboard i sidomenyn** och **färdiga kort** som du kan lägga på vilken dashboard som helst. Bygger på samma lokala API och bibliotek (`python-duco-connectivity`) som Home Assistants officiella Duco-integration, men lägger till tidsstyrd boost, skrivgräns-koll, filterpåminnelse och ett fullständigt gränssnitt.

> Utvecklad och testad mot en simulerad Duco-box i Home Assistant 2026.2. Ännu inte körd mot en fysisk box – se "Om något inte stämmer" längst ned.

## Installation

1. Lägg mappen `custom_components/duco_plus` i din Home Assistant-konfiguration (eller installera via Marketplace/HACS från GitHub-repot).
2. Starta om Home Assistant.
3. **Inställningar → Enheter & tjänster → Lägg till integration → Duco Plus.** Aggregatet hittas oftast automatiskt (mDNS/DHCP). Annars skriver du in IP-adressen till Duco Connectivity Board.

Du får direkt ett nytt menyval **Ventilation** i sidomenyn. Korten laddas automatiskt på alla dashboards, inget Lovelace-resurs-steg behövs.

> Har du redan den officiella `Duco`-integrationen? Du kan köra båda, men då läser två integrationer av samma box. Det är ofarligt (läsning är obegränsad), men ta bort den ena när du är nöjd.

## Vad du får

**Entiteter** (skapas bara för det din box faktiskt rapporterar):

| Typ | Innehåll |
|---|---|
| Fläkt | Hastighet 33/66/100 % samt förinställningen *auto* |
| Select | Alla ventilationslägen noden erbjuder (AUTO, MAN1–3, CNT…, EMPT) |
| Knappar | Automatik · Boost (standard 30 min) · Avsluta boost |
| Sensorer | Målflöde, läge, tid kvar i läget, filtertid kvar (dagar), boost slutar, skrivningar kvar idag, Wi-Fi-signal, uteluft/tilluft/frånluft/avluft och värmeåtervinning (verkningsgrad) på modeller med temperaturer, CO₂/fukt/temperatur från rumsgivare |
| Binära sensorer | Problem per delsystem, *Filterbyte behövs* |
| Switch | Identifiera (blinka) per nod |
| Number | Bypass-måltemperatur per zon (modeller med bypass) |

**Tjänster** (för automationer och korten):

- `duco_plus.set_level` – `level`: `auto`, `away`, `low`, `medium`, `high`; valfritt `minutes` så går aggregatet tillbaka till automatik efteråt.
- `duco_plus.set_state` – rå tillståndskod, t.ex. `MAN2`.
- `duco_plus.cancel_boost` – avbryt pågående boost.
- `duco_plus.refresh` – läs av direkt.

**Inställningar** (kugghjulet på integrationen): uppdateringsintervall, hur många dagar kvar på filtret du vill bli varnad, standardlängd för boost.

## Dashboard-kort

Alla kort fungerar utan entitets-ID:n och har valfria alternativ: `title`, `language` (`auto`, `sv`, `en`), `entry_id` (bara vid flera aggregat), `hide_if_empty: true`.

| Kort | Visar |
|---|---|
| `custom:duco-plus-control-card` | Snurrande fläkt med flödesring, Auto/Låg/Medel/Hög/Borta, boost 15 min/30 min/1 h/2 h med nedräkning |
| `custom:duco-plus-mini-card` | Liten tile för surfplatta/väggpanel |
| `custom:duco-plus-status-card` | Chips: läge, flöde, filter, CO₂, fukt, Wi-Fi, problem |
| `custom:duco-plus-air-card` | CO₂ och luftfuktighet per rum med färgskala |
| `custom:duco-plus-climate-card` | Luftvägen med temperaturer och verkningsgrad |
| `custom:duco-plus-filter-card` | Dagar kvar på filtret |
| `custom:duco-plus-rooms-card` | Rum/don med eget läge |

Färdig dashboard: `dashboards/ventilation_dashboard.yaml`. Alla kortalternativ: `dashboards/exempel_kort.yaml`. Exempelautomationer: `dashboards/exempel_automationer.yaml`.

## Viktigt att veta om Duco-boxen

- **200 ändringar per dygn.** Boxen stoppar skrivningar när kvoten är slut (nollställs vid midnatt). Sensorn *Skrivningar kvar idag* och kontrollkortet varnar när det börjar ta slut. En tidsstyrd boost kostar två skrivningar (start och återgång till automatik).
- **Boost-timern körs i Home Assistant**, eftersom en hastighet som sätts via API:t alltid blir en permanent manuell override (den officiella integrationen fungerar likadant). Ändrar du läge i Duco-appen under en boost släpper integrationen timern. Startas Home Assistant om under en boost hanteras det rätt.
- **Silent är en frånluftsbox** (såvitt jag vet utan värmeåtervinning). Då visas inga temperaturer, verkningsgrad eller bypass – korten döljs i sidopanelen i stället för att visa tomma rutor.
- Fasta hastigheter sätts med lägeskod `MAN1–3` (eller `CNT1–3` om bara de erbjuds).

## Om något inte stämmer

Sätt `logger: logs: custom_components.duco_plus: debug` och `duco_connectivity: debug` i `configuration.yaml`, och skicka loggen. Öppna sidan `http://<aggregatets-IP>/api` i webbläsaren för att se vilken API-version boxen använder (kräver 2.1 eller nyare).

## Utveckling

```
pip install pytest-homeassistant-custom-component python-duco-connectivity==0.18.0
pytest
```

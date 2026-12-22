"""Simule les capteurs des fours et envoie les mesures vers un Eventstream (custom endpoint, protocole Event Hub).

Test local :  python generateur/simuler_flux.py --dry-run --messages 12 --intervalle 0
Envoi réel :  définir EVENTSTREAM_CONNECTION et EVENTSTREAM_NAME, puis
              python generateur/simuler_flux.py --incident F03 --incident-apres 60
"""
import argparse
import json
import os
import random
import time
from datetime import datetime, timedelta, timezone

FOURS = [f"F{i:02d}" for i in range(1, 7)]
CONSIGNE = {"F01": 900, "F02": 905, "F03": 950, "F04": 920, "F05": 980, "F06": 910}


def mesure(four, n, incident, rng, maintenant=None, precurseur=False):
    """Une mesure ; quelques anomalies réalistes sont injectées volontairement."""
    ts = maintenant or datetime.now(timezone.utc)
    temp = CONSIGNE[four] + rng.gauss(0, 3) + (70 if incident else 0)
    vib = rng.gauss(2.2, .25) + (1.6 if incident or precurseur else 0)
    m = {"event_id": f"{four}-{ts:%Y%m%d%H%M%S%f}-{n}", "four_id": four, "event_time": ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
         "temperature": round(temp, 1), "unite": "C", "consigne_c": CONSIGNE[four],
         "humidite_pct": round(rng.gauss(12, 1.5), 1), "vibration_mm_s": round(vib, 2)}
    x = rng.random()
    if x < .005:
        m["temperature"], m["unite"] = round(m["temperature"] * 9 / 5 + 32, 1), "F"
    elif x < .015:
        m["event_time"] = (ts - timedelta(minutes=rng.randint(2, 10))).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return m


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--intervalle", type=float, default=5, help="secondes entre deux tours (6 mesures par tour)")
    a.add_argument("--messages", type=int, default=0, help="arrêt après N messages (0 = sans fin)")
    a.add_argument("--incident", choices=FOURS, help="four à mettre en surchauffe")
    a.add_argument("--incident-apres", type=float, default=0, help="secondes avant la surchauffe ; la vibration monte dès la moitié")
    a.add_argument("--dry-run", action="store_true", help="affiche les messages sans les envoyer")
    a.add_argument("--graine", type=int)
    o = a.parse_args(argv)
    rng, debut, envoyes = random.Random(o.graine), time.monotonic(), 0

    producteur = None
    if not o.dry_run:
        from azure.eventhub import EventData, EventHubProducerClient
        producteur = EventHubProducerClient.from_connection_string(
            os.environ["EVENTSTREAM_CONNECTION"], eventhub_name=os.environ["EVENTSTREAM_NAME"])
    try:
        while not o.messages or envoyes < o.messages:
            ecoule = time.monotonic() - debut
            tour = [mesure(f, envoyes, f == o.incident and ecoule >= o.incident_apres, rng,
                           precurseur=f == o.incident and ecoule >= o.incident_apres / 2) for f in FOURS]
            tour += [dict(m) for m in tour if rng.random() < .005]  # doublon : même event_id
            if producteur:
                lot = producteur.create_batch()
                for m in tour:
                    lot.add(EventData(json.dumps(m)))
                producteur.send_batch(lot)
            else:
                for m in tour:
                    print(json.dumps(m))
            envoyes += len(tour)
            time.sleep(o.intervalle)
    except KeyboardInterrupt:
        pass
    finally:
        if producteur:
            producteur.close()
    return envoyes


if __name__ == "__main__":
    main()

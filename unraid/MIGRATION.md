# Unraid-Migration auf 1.0.0+rw.1

Der Branch basiert auf RoWe90 `d0d5e58e` und srvskr1 `987de7a4`. Die beiden historischen Trees haben die SHA `03a3dbeccbf0127353f6dae64ba4317df940d40e`. Alle 54 Änderungen des Upstreams sind in der Historie enthalten. Website-Telemetrie, fremde Commit-Identitäten sowie die Veröffentlichung bei PyPI und Homebrew sind ausgeschlossen.

## Getrenntes Staging

Das Staging läuft in einem eigenen Compose-Projekt auf Port 9443 mit einem eigenen Caddy-Zertifikat und Passwort. Nur der Gateway veröffentlicht einen Port. Der App-Container hat ein internes Netzwerk ohne Internetzugang. Der Scheduler fehlt. Die Datenkopie enthält Profil, Dokumente und Datenbank. Die Vorbereitung verwirft die produktiven Mail-, KI- und Benachrichtigungseinstellungen und kopiert keine Zugangsdaten aus `.env`, OAuth-Dateien oder Caddy. Die Kopie enthält weiterhin personenbezogene Daten. Halte sie privat.

1. Prüfe den freien Port, ausreichend Speicherplatz und das Quellverzeichnis. Verwende einen **konsistenten, ausgepackten Snapshot** mit `jobhunt.db`, `profile.toml`, `config.toml` und den Ausgabeordnern. Eine ungesicherte Kopie einer laufenden SQLite-Datenbank genügt nicht. Der Snapshot muss zum Zeitpunkt der Aufnahme konsistent sein. Eine später geplante Produktionsumstellung benötigt eine neue Sicherung.
2. Wechsle in ein separates Checkout des Migrationsbranches. Die folgenden Befehle laufen im Repository-Stamm. Erzeuge ein eigenes Gateway-Passwort. Ersetze die Platzhalter vor dem Start und halte das Passwort lokal.

```bash
umask 077
docker run -it --rm caddy:2.10-alpine caddy hash-password
# unraid/.env.staging im Editor anlegen. Keine produktive .env verwenden.
```

```dotenv
STAGING_HOST=tardis.local
STAGING_PORT=9443
STAGING_PASSWORD_HASH='HIER_DEN_BCRYPT_HASH_EINTRAGEN'
PUID=1000
PGID=1000
```

3. Starte die isolierte Prüfung. Das Skript verweigert ein bestehendes Ziel. Es baut das Image, prüft beide Layouts mit fiktiven Daten, mountet den Snapshot nur lesend, vergleicht alle bisherigen Spalten von jobs, runs und run_log und prüft Integrität sowie Dokumentordner. Es schreibt ausschließlich in neue Verzeichnisse. Ungewöhnliche Ausgabepfade und fehlende Ordner müssen zuerst geprüft werden.

```bash
bash unraid/stage.sh /pfad/zum/ausgepackten-snapshot
docker cp Stellenpilot-Staging-Gateway:/data/caddy/pki/authorities/local/root.crt ./staging-root.crt
curl --cacert ./staging-root.crt -u stellenpilot https://tardis.local:9443/healthz
docker cp scripts/smoke_application_flow.py Stellenpilot-Staging:/tmp/smoke.py
docker exec Stellenpilot-Staging python /tmp/smoke.py --home /data --job-id "$JOB_ID" --cv-style lebenslauf --cv-focus balanced --cv-education compact --no-llm
```

Setze `JOB_ID` zuvor auf eine bekannte ID der Kopie. Prüfe den Fingerabdruck der Staging-CA lokal vor dem Vertrauen. Teste den Zugriff ohne Anmeldung (401), das Dashboard nach Anmeldung, PDF, DOCX und ZIP für alte und neue Unterlagen, die tatsächlichen Bewerbungsstatus und die Spracheinstellungen. Das Datum historischer Bewerbungen ist teilweise aus der letzten Statusänderung rekonstruiert. Die Darstellung in alten Wochen kann deshalb abweichen.

Die produktiven Schlüssel bleiben außerhalb des Tests. Für den getrennten OpenCode-Livetest sind eine bewusste Freigabe zur Übermittlung der Bewerberdaten und eine ausgehende Verbindung nötig. Verwende vorzugsweise ein synthetisches Profil. Das Standard-Staging lässt keine externen Aufrufe zu. Beende es mit `docker compose --env-file unraid/.env.staging -f unraid/compose.staging.yaml down`. Daten und Zertifikate bleiben erhalten.

## Produktionsbackup und Rückkehr

Erst nach Freigabe ein Wartungsfenster beginnen. Notiere die laufenden Container und den aktiven Scheduler. Beende Scheduler, Gateway und App mit dem bisherigen Compose-Projekt per `stop`. Die Container müssen für die Sicherung noch existieren. Verifiziere, dass kein weiterer Prozess auf die Daten schreibt. Das Backup-Skript ermittelt den Appdata-Mount aus `Stellenpilot` und bricht bei laufenden Containern ab. Sichere zusätzliche externe Volumes und Compose-Overrides separat.

```bash
BACKUP=/mnt/user/backups/stellenpilot-$(date +%Y%m%d-%H%M%S)
bash unraid/backup.sh "$BACKUP" /mnt/user/appdata/stellenpilot-source/unraid
(cd "$BACKUP" && sha256sum -c SHA256SUMS)
mkdir -m 700 "$BACKUP/restore-test"
tar -xpf "$BACKUP/appdata.tar" -C "$BACKUP/restore-test"
```

Prüfe die Rücksicherung zuerst mit einer getrennten Kopie und dem alten Image. Sichere ein zweites Exemplar außerhalb des Servers. Das Archiv enthält private Schlüssel. Verwende für die Umstellung erst nach der Abnahme das feste freigegebene Image für App und Scheduler. Verifiziere SHA, DB-Integrität, Zeilenzahlen, Anmeldung und Downloads vor dem Neustart des Schedulers.

Bei einem Fehler alle neuen Dienste stoppen, ihren Datenstand getrennt sichern und das fehlgeschlagene Appdata-Verzeichnis beiseite verschieben. Prüfe die Prüfsummen, lade die alten Images mit `docker load -i "$BACKUP/images.tar"` und ordne die gesicherten IDs aus `images.txt` wieder den früheren Tags zu. Stelle den Inhalt von `stack/` im alten Compose-Verzeichnis wieder her. Entpacke das vollständige Appdata-Archiv mit erhaltenen Eigentümern in das leere ursprüngliche Verzeichnis aus `data-path`. Kontrolliere die Pfade und IDs vor dem Start. Starte die alte App und den Gateway mit `docker compose up -d --no-build --pull never stellenpilot gateway`. Vergleiche erneut DB-Integrität, Status, Notizen und Downloads. Aktiviere den Scheduler nur, wenn er vorher aktiv war.

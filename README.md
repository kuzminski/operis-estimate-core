# OPERIS Estimate Core

**Default for AI agents: [AGENTS.md](AGENTS.md) · [catalog-first autonomous workflow and DBF price sources](docs/AGENT_AUTONOMY.md).** For a PDF-to-ATH task, do not use the legacy individual pricing exporter. Use the native KNR/KNNR workflow, restore actual RMS, then resolve resource prices; disclose every incomplete gate.

**V2 (agent-first, phase 1):** [CLI and private data workflow](docs/AGENT_FIRST_V2.md). The older Django screens remain available as legacy; the new price-free headless workflow is independent of OPERIS Main.

Minimalna aplikacja przeglądarkowa Django dla dwóch kont operatora. Serwer odczytuje PDF z warstwą tekstową, XLSX i tabelaryczny CSV, zapisuje wynik w rewizji, pokazuje sugestie dopasowania, wycenia wyłącznie pozycje z dozwolonym dowodem ceny i generuje arkusz kontroli.

## Stan demonstracji

- Dozwolone źródła podstaw i cen nie są dołączone. Każdy zbiór trzeba załadować z potwierdzonym prawem użycia, wersją i lokalizatorem źródła.
- CSV dla NORMY jest plikiem `PROBA_`. Jego nagłówki i zachowanie w docelowym STANDARD pozostają niezweryfikowane. Nie wysyła cen do NORMY.
- Gemini, OCR, lokalne modele, osobny worker, publiczna rejestracja i panel administratora nie są używane.
- Wdrożenie i odtworzenie w Google Cloud pozostają oczekujące na zatwierdzony projekt, bazę i procedurę kopii.

## Zestaw demonstracyjny

Minimalne syntetyczne dane, konfiguracja Neon/Cloud Run i ręczna lista odbioru w NORMie opisane są w [docs/FINALIZACJA_DEMO.md](docs/FINALIZACJA_DEMO.md). Dane w `demo/` są fikcyjne i przeznaczone wyłącznie do próby aplikacji.

## Lokalny start

Wymagany jest Python 3.14. Utwórz prywatne środowisko w katalogu projektu, ustaw `DJANGO_SECRET_KEY` oraz `DEBUG=true` w bieżącym terminalu i zainstaluj przypięte zależności.

```bash
python -m venv .venv
python -m pip install -r requirements.txt
```

Ustaw zmienną `DJANGO_SECRET_KEY` w bieżącym terminalu. Nie zapisuj jej w repozytorium. Domyślna lokalna baza SQLite przechowuje tylko dane aplikacji. Zastosuj migracje i utwórz maksymalnie dwa konta operatora przy użyciu promptu hasła.

```bash
python manage.py migrate --noinput
python manage.py create_operator operator1
python manage.py create_operator operator2
python manage.py runserver 127.0.0.1:8000
```

Otwórz `http://127.0.0.1:8000/login/`. Do testów używana jest tymczasowa baza Django.

## Dozwolone źródła

W repozytorium nie ma przykładowego katalogu ani cennika. Operator może załadować wyłącznie własny CSV po sprawdzeniu warunków licencji. Każdy import wymaga źródła, wersji, podstawy licencji, zakresu dozwolonego użycia i hasha pliku. Zastąpienie istniejącej wersji jest odrzucane.

CSV podstaw używa kolumn `code,edition,description,unit` i opcjonalnie `scope,material,dimensions,technology,locator`. CSV cen wymaga `code,edition,amount,unit,currency,convention,evidence_locator` i może zawierać `region,valid_from,valid_until`. Cena musi być w PLN i w konwencji `PLN_NET_FULL_WORK`. Lokator dowodu jest wymagany, także dla ceny równej zero. Flagi `--allow-matching`, `--allow-price-assignment` i `--allow-export` ustawiaj tylko w zakresie potwierdzonym licencją.

```bash
python manage.py load_source_csv --kind references --file PATH --username operator1 --name NAZWA --dataset-version WERSJA --source-name ZRODLO --license-basis PODSTAWA-LICENCJI --permitted-use ZAKRES-UZYCIA --allow-matching
python manage.py load_source_csv --kind prices --file PATH --username operator1 --name CENNIK --dataset-version WERSJA --source-name ZRODLO --license-basis PODSTAWA-LICENCJI --permitted-use ZAKRES-UZYCIA --allow-price-assignment
```

Wszystkie rekordy są walidowane przed zapisem. Niepoprawny wiersz nie tworzy częściowego zestawu. Pliki źródłowe pozostają poza repozytorium i nie są wysyłane do procesu budowania obrazu.

Załadowanie nowej wersji o tej samej nazwie dezaktywuje poprzednią przy nowych dopasowaniach. Zapisane rewizje zachowują własny obraz źródeł i pochodzenia.

## Kontrola i korekta

Niepewne dopasowanie wymaga decyzji operatora. Każda korekta tworzy nową rewizję z autorem i powodem. Zmiana podstawy, jednostki lub opisu uruchamia ponowną kwalifikację ceny. Cena może być wybrana tylko ze zgodnego, dozwolonego źródła z dowodem. Obliczenia używają `Decimal`, a wartość wiersza zaokrąglają metodą `ROUND_HALF_UP` do grosza.

Arkusz XLSX służy kontroli i zachowuje pochodzenie. Rekordy z zakazem eksportu nie są umieszczane w pobieranym arkuszu. CSV dla NORMY jest zawsze oznaczony `PROBA_`, używa separatora średnikowego i UTF-8 z BOM oraz zawiera wyłącznie ilości. Odbiór tego pliku wymaga importu i ponownego otwarcia w docelowym, licencjonowanym STANDARD.

## Testy i kontener

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test estimate.tests
```

Obraz uruchamia jeden proces Gunicorn z dwoma wątkami. Baza produkcyjna wymaga `DATABASE_URL` PostgreSQL z TLS, a `DJANGO_SECRET_KEY` przekazuje się przez menedżer sekretów. Ustaw dokładny host usługi w `ALLOWED_HOSTS` i `CSRF_TRUSTED_ORIGINS`, włącz `SECURE_SSL_REDIRECT` oraz `SECURE_COOKIES`. Przed pierwszym dostępem wykonaj migrację i utwórz konta z terminala operatora.

## Kopia i odtworzenie PostgreSQL

Zapisuj kopię w szyfrowanej lokalizacji poza bazą. `PGSERVICE` wskazuje prywatny wpis połączenia, `BACKUP_FILE` — nowy plik kopii, a cel odtworzenia musi być oddzielną pustą bazą.

```bash
pg_dump --format=custom --no-owner --no-acl --file "$BACKUP_FILE"
pg_restore --exit-on-error --no-owner --no-acl --dbname 'service=operis_restore_test' "$BACKUP_FILE"
```

Po odtworzeniu zaloguj się na konto operatora, otwórz zapisaną rewizję i wygeneruj arkusz kontroli. Nie wpisuj poświadczeń do poleceń, historii terminala ani repozytorium.

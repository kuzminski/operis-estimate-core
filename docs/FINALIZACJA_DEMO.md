# Finalizacja demo — OPERIS Estimate Core

Status po przeglądzie: lokalna aplikacja gotowa do syntetycznego pokazu; Neon/PostgreSQL, Cloud Run i wymiana z NORMą czekają na dostęp oraz czynności właściciela. Nie utworzono zasobów chmurowych ani nie wykonano migracji w zewnętrznej bazie.

## Syntetyczny przebieg użytkownika

Pliki w `demo/` zawierają wyłącznie fikcyjne kody i ceny, bez danych NORMY ani danych klientów. Używaj ich wyłącznie do demonstracji aplikacji. Ładowanie dla jednego lokalnego operatora:

```bash
python manage.py load_source_csv --kind references --file demo/references.csv --username operator1 --name DEMO-REFERENCES --dataset-version DEMO-2026 --source-name SYNTHETIC --license-basis SYNTHETIC_ONLY --permitted-use DEMO_ONLY --allow-matching --allow-export
python manage.py load_source_csv --kind prices --file demo/prices.csv --username operator1 --name DEMO-PRICES --dataset-version DEMO-2026 --source-name SYNTHETIC --license-basis SYNTHETIC_ONLY --permitted-use DEMO_ONLY --allow-price-assignment --allow-export
```

W przeglądarce zaloguj się jako `operator1`, wczytaj `demo/estimate.csv`, skoryguj trzecią pozycję z `BRAK-DO-KOREKTY` na `SYN-KNR-03`, zapisz rewizję i otwórz kosztorys ponownie. Oczekiwane po korekcie: 3 pozycje, 3 wyceny i suma **2 133,00 PLN**. Pobierz XLSX kontroli i oznaczony `PROBA_` CSV. CSV przenosi ilości oraz kody fikcyjne, bez cen. Ten przebieg potwierdza jedynie działanie syntetycznej ścieżki aplikacji.

## Dostęp właściciela wymagany przed zewnętrznym demo

W jednej sesji przygotuj:

1. Zatwierdzony projekt Google Cloud z włączonym billingiem, regionem oraz akceptacją kosztów Cloud Run, Cloud Build i Artifact Registry. `gcloud run deploy --source` może zbudować i zapisać obraz w Artifact Registry. Nie uruchamiaj go przed akceptacją kosztów.
2. Zatwierdzony projekt/branch Neon oraz rolę aplikacji. Zapisz dwa connection stringi: pooled (host z `-pooler`) dla usługi, direct (bez `-pooler`) do migracji, `pg_dump` i `pg_restore`. Używaj TLS `sslmode=require`.
3. Decyzję, czy zewnętrzne demo ma pozostać wyłącznie syntetyczne. Nie przekazuj rzeczywistych cenników ani kosztorysów, dopóki prawa do ich użycia i przechowywania nie są potwierdzone.
4. Dostęp do licencjonowanego stanowiska NORMa STANDARD, numer wersji oraz osobną kopię/testowy kosztorys do ręcznej próby importu.

Poświadczeń nie wklejaj do repozytorium, plików `.env`, poleceń zapisanych w historii ani czatu. Na lokalnym Windowsie `gcloud`, `psql`, `pg_dump`, `pg_restore` i Docker nie występują w `PATH`; dostępny jest Cloud Shell opisany niżej.

## Najkrótsza konfiguracja Neon i Cloud Run

### Narzędzia

Najprostsza droga bez lokalnej instalacji to [Google Cloud Shell](https://shell.cloud.google.com): `gcloud` i Docker są tam dostępne od razu, a sesja używa zalogowanego konta Google. Prywatne repozytorium sklonuj po skonfigurowaniu dostępu GitHub albo pobierz prywatny ZIP z GitHub i wgraj go przez Cloud Shell. W użytej sesji konto `gcloud` jest aktywne, ale projekt nie jest wybrany; widocznych jest kilka projektów, więc wybór należy do właściciela. `psql`, `pg_dump` i `pg_restore` już są dostępne jako PostgreSQL CLI **16.16**. Jeśli projekt Neon używa serwera o wyższej głównej wersji, przed kopią/odtworzeniem dobierz klienta tej samej lub nowszej wersji.

Alternatywa na Windows: użyj podpisanego [instalatora Google Cloud CLI dla bieżącego użytkownika](https://docs.cloud.google.com/sdk/docs/install-sdk), uruchom `gcloud init` i zainstaluj PostgreSQL Command Line Tools (zawiera `psql`, `pg_dump`, `pg_restore`). To wygodne, gdy wdrożenie ma korzystać z istniejącego lokalnego checkoutu.

W tej sesji nie znaleziono zmiennych `DATABASE_URL` ani `NEON_DIRECT_URL`. Do rzeczywistych testów właściciel musi wskazać docelowy projekt GCP oraz ustawić połączenia Neon w Cloud Shell lub Secret Manager. Wartości connection stringów pozostają poza czatem.

### Baza i konta

W Neon otwórz **Connect**, wybierz bazę i rolę, skopiuj oba connection stringi. Aplikacja używa standardowego `DATABASE_URL`; dla Cloud Run wybierz pooled URL. Do migracji i kopii Neon zaleca direct URL, ponieważ PgBouncer w trybie transakcyjnym nie obsługuje części operacji wymagających połączenia bezpośredniego.

Na zatwierdzonej, testowej bazie ustaw lokalnie `DATABASE_URL` na direct URL i `DJANGO_SECRET_KEY` na losową wartość, której użyje usługa. W istniejącym checkoutcie wykonaj:

```bash
python -m pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py create_operator operator1
```

Hasło wpisz tylko w prompt. Drugie konto twórz tylko, jeśli jest potrzebne. Następnie załaduj syntetyczne pliki poleceniami z sekcji wyżej. Dla próby PostgreSQL użyj odrębnej gałęzi/bazy demonstracyjnej; nie uruchamiaj Django test runnera na danych roboczych.

### Sekrety i usługa

Zaloguj `gcloud` na zatwierdzonym projekcie i wstaw pooled URL oraz losowy sekret Django do Google Secret Manager; przyznaj tożsamości usługi dostęp tylko do tych dwóch sekretów. Pliki konfiguracyjne przykładowe są w repozytorium, a rzeczywisty `cloudrun-demo.env.yaml` pozostaje lokalny i jest wykluczony z uploadu.

Poniższy szkielet uruchom w Bashu, po ustawieniu `PROJECT_ID` i `REGION`. Wartości poświadczeń są pobierane cichym promptem lub generowane w pamięci, nie wpisywane jako argumenty poleceń:

```bash
gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
gcloud iam service-accounts create operis-estimate-core
RUNTIME_SA="operis-estimate-core@${PROJECT_ID}.iam.gserviceaccount.com"
read -rs -p "Pooled Neon DATABASE_URL: " APP_DATABASE_URL; echo
printf '%s' "$APP_DATABASE_URL" | gcloud secrets create operis-estimate-db-url --data-file=-
DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
printf '%s' "$DJANGO_SECRET_KEY" | gcloud secrets create operis-estimate-django-key --data-file=-
for SECRET in operis-estimate-db-url operis-estimate-django-key; do
  gcloud secrets add-iam-policy-binding "$SECRET" \
    --member="serviceAccount:$RUNTIME_SA" --role=roles/secretmanager.secretAccessor
done
unset APP_DATABASE_URL DJANGO_SECRET_KEY
```

`DATABASE_URL` użyty przez Cloud Run powinien być pooled. W osobnym terminalu wykonaj migrację i utwórz konta z direct URL, jak w poprzedniej sekcji. Jeżeli nazwy sekretów istnieją, dodaj nową wersję zamiast tworzyć je ponownie (`gcloud secrets versions add ... --data-file=-`).

Konto wdrażające musi mieć role `roles/run.sourceDeveloper`, `roles/serviceusage.serviceUsageConsumer` i `roles/iam.serviceAccountUser` dla utworzonej tożsamości usługi. Jeśli ich nie ma, nadaje je właściciel projektu.

Utwórz `cloudrun-demo.env.yaml` z tymczasowym hostem startowym:

```yaml
DEBUG: "false"
ALLOWED_HOSTS: ".run.app"
CSRF_TRUSTED_ORIGINS: ""
SECURE_SSL_REDIRECT: "true"
SECURE_COOKIES: "true"
```

Wykonaj wdrożenie z katalogu repozytorium:

```bash
gcloud run deploy operis-estimate-core-demo --source . \
  --project "$PROJECT_ID" --region "$REGION" \
  --service-account "$RUNTIME_SA" --allow-unauthenticated \
  --min 0 --max 1 --concurrency 2 --cpu 1 --memory 1Gi --timeout 90s \
  --cpu-throttling \
  --env-vars-file cloudrun-demo.env.yaml \
  --set-secrets 'DATABASE_URL=operis-estimate-db-url:1,DJANGO_SECRET_KEY=operis-estimate-django-key:1'
```

Obraz uruchamia jeden proces Gunicorn z dwoma wątkami. `--allow-unauthenticated` udostępnia ekran logowania; aplikacja nadal wymaga konta.

Po utworzeniu usługi pobierz jej `status.url` i od razu zaktualizuj `ALLOWED_HOSTS` do samego hosta z tego adresu, a `CSRF_TRUSTED_ORIGINS` do dokładnego `https://<host>`:

```bash
SERVICE_URL="$(gcloud run services describe operis-estimate-core-demo --project "$PROJECT_ID" --region "$REGION" --format='value(status.url)')"
SERVICE_HOST="${SERVICE_URL#https://}"
gcloud run services update operis-estimate-core-demo --project "$PROJECT_ID" --region "$REGION" \
  --update-env-vars "ALLOWED_HOSTS=$SERVICE_HOST,CSRF_TRUSTED_ORIGINS=https://$SERVICE_HOST"
```

Usuń tymczasową wartość `.run.app`. Potem sprawdź logowanie i HTTPS. Nie używaj wildcardu `https://*.run.app`.

Cloud Shell lub lokalna konfiguracja nie zweryfikuje z góry ceny usług Google/Neon. Kontynuuj wyłącznie w projekcie i planie zaakceptowanym przez właściciela. [Cloud Shell](https://docs.cloud.google.com/shell/docs/launching-cloud-shell) · [wdrożenie Cloud Run ze źródła](https://docs.cloud.google.com/run/docs/deploying-source-code) · [połączenie Neon](https://neon.com/docs/get-started/connect-neon) · [pooling Neon](https://neon.com/docs/connect/connection-pooling)

## Rzeczywista próba PostgreSQL oraz backup/restore

Po otrzymaniu dostępu wykonaj `migrate` i syntetyczny przebieg użytkownika na oddzielnej bazie/gałęzi Neon. Zapisz kosztorys, zmień rewizję, rozłącz aplikację, połącz ponownie i otwórz zapis; powtórz odmowę dostępu drugim kontem. Dopiero wtedy oznacz zgodność PostgreSQL jako sprawdzoną.

Zainstalowanymi klientami PostgreSQL tej samej lub nowszej głównej wersji niż serwer wykonaj kopię na szyfrowanym nośniku poza bazą. Użyj direct URL bez `-pooler`; przywróć do pustej, oddzielnej testowej bazy:

```bash
pg_dump --format=custom --no-owner --no-acl --dbname "$NEON_DIRECT_URL" --file "$BACKUP_FILE"
pg_restore --exit-on-error --no-owner --no-acl --dbname "$NEON_RESTORE_URL" "$BACKUP_FILE"
```

Po przywróceniu otwórz kosztorys w aplikacji skonfigurowanej z `NEON_RESTORE_URL`, sprawdź rewizję i XLSX oraz potwierdź odmowę drugiego konta. Nie odtwarzaj na produkcyjnej gałęzi. Nie uruchomiono tej próby: narzędzia CLI są dostępne, ale brakuje URL/poświadczeń Neon i wybranego projektu GCP.

## Krótki odbiór ręczny w NORMa STANDARD

Na licencjonowanym stanowisku użyj kopii pustego kosztorysu/testowego projektu i wygenerowanego `PROBA_*.csv`. W kreatorze importu CSV dobierz pola pozycji, opisu, jednostki i ilości. Zapisz jako nowy kosztorys, zamknij, otwórz ponownie i porównaj 3 pozycje, jednostki, ilości `8,40`, `5`, `1`, opis i kody z CSV. Zanotuj wersję STANDARD, kodowanie, wynik importu i ewentualny komunikat. Nie uruchamiaj przeliczania KNR/RMS dla syntetycznych kodów. Nie oznaczaj integracji jako zweryfikowanej, jeśli importer odrzuci plik lub zmieni dane; poprawność formatu/ustawień dla docelowej wersji pozostaje `PENDING` do rzeczywistego odbioru.

## Dziennik finalizacji

- Repozytorium `main` było czyste na `d04a6aa`; `d04a6aa` jest bezpośrednim dzieckiem `e3e2491` i oba wskazują tę samą historię co `origin/main`.
- Jedyny potwierdzony problem w celowanym przeglądzie: ręczne ceny nie respektowały normalizacji kodu/wydania/jednostki przy rozbieżnych zapisach źródeł. Naprawiono listę opcji i walidację po stronie serwera; test obejmuje warianty z dwoma cenami regionalnymi.
- Wykonano test poprawki i istniejącą lokalną suite po finalizacji. Testy lokalne nie zastępują próby PostgreSQL, Linux/Cloud Run ani odbioru w NORMie.
- Demo zewnętrzne, rzeczywiste źródła danych, backup/restore Neon oraz Norma STANDARD pozostają `PENDING` do czynności właściciela.

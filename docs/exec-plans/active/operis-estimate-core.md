# OPERIS Estimate Core · minimalny PLAN-01 i ExecPlan

| Pole | Wartość |
|---|---|
| Wersja zakresu | PLAN-01 v1.2 · na podstawie dyrektywy właściciela **Absolute Minimum Complexity** |
| Stan | `APPROVED` · właściciel zatwierdził realizację T0–T4 dnia 2026-12-15. Żaden etap wykonania nie jest zaliczony. |
| Punkt odniesienia | [PLAN-01 v1.1](OPERIS_ESTIMATE_CORE_PLAN_01_v1.1.md), SHA-256 `2792e7e48c1a63f178c31e126e9721e484b3c4551733cdeed3b397ff040b8bdc` |
| Repozytorium | Osobne repozytorium `operis-estimate-core` po rozpoczęciu wykonania. Ścieżki kodu niżej są względem jego katalogu głównego. |

## Cel i zredukowany PLAN-01 v1.2

Kosztorysant loguje się w przeglądarce, wgrywa przedmiar, dostaje rozpoznane pozycje i roboczą wycenę opartą na dostępnych, dozwolonych źródłach, poprawia wyjątki, zapisuje wynik i otwiera go ponownie z listy kosztorysów. Pobiera arkusz kontroli oraz plik wymiany i importuje go na licencjonowanym stanowisku NORMa STANDARD. Odbiór wymaga, aby ten sam operator uzyskał porównywalny sprawdzony wynik w NORMIE szybciej niż dotychczasową metodą.

| Decyzja | Zakres na start |
|---|---|
| Dwa konta | Django z gotowym logowaniem sesyjnym, szablonami serwerowymi i formularzami. Operator tworzy maksymalnie dwa konta bez rejestracji publicznej. Każde konto pracuje na własnych kosztorysach i dopuszczonych źródłach. Jeden widok listy, jeden formularz importu i jeden ekran pozycji z korektami i pobraniami. |
| Jeden proces i jedno aktywne obliczenie | Jeden proces serwera WSGI z dwoma wątkami, przetwarzanie w ramach żądania i jedna blokada w PostgreSQL. Krótko żyjący proces parsera służy wyłącznie do zamknięcia odczytu pliku po przekroczeniu limitu. Brak osobnego workera i kolejki. |
| Jedna baza | PostgreSQL, preferowany Neon dla demonstracji na Cloud Run. Baza utrwala konta, legalnie pozyskane wersje referencji i cen, zapisane kosztorysy oraz ich rewizje. Pliki źródłowe są robocze, a odczytany wynik i pochodzenie pozostają w rewizji. Projekcje generuje się z rewizji na żądanie. Operator zachowuje oryginalny plik. Cloud Storage rozważ tylko po pomiarze konkretnej potrzeby trwałego przechowywania dokumentów. |
| Podstawowe formaty | Tekstowy PDF, XLSX i tabelaryczny CSV na wspólnym wejściu. XLSX to także ścieżka użycia skorygowanej tabeli dla skanu lub nieznanego układu. CSV dla wersjonowanych referencji i cen. Arkusz wyjściowy służy kontroli. Jeden zweryfikowany format i dialekt NORMY, z CSV jako pierwszym kandydatem. TXT, OCR, ATH/ATH2 i drugi dialekt pozostają poza startowym zakresem. |
| Hosting | Jeden obraz Linux, jeden mechanizm demonstracyjnego wdrożenia na Cloud Run, jedna baza w zatwierdzonej lokalizacji. Lokalnie ten sam kod z odrębną bazą testową. Startowy profil Cloud Run to 1 vCPU, 1 GiB RAM, 0–1 instancji, dwa równoczesne żądania i rozliczanie za żądania. Zweryfikuj ten profil na rzeczywistym pliku przed powiększeniem zasobów. |
| Gemini | Pierwszy przebieg wykorzystuje reguły i RapidFuzz. Jeden adapter Gemini API tylko po próbie, która wykaże poprawę sugestii z legalnego zbioru kandydatów przy niewielkim koszcie. Korzystanie z aplikacji i jej odbiór nie zależą od AI. |

Poza MVP pozostają współdzielenie projektów, hierarchia ról, rozbudowany audyt, trwała obsługa zadań, wieloprofilowy eksport, CI/CD, integracja z OPERIS, lokalny LLM i GPU. Zapisuj jedynie identyfikowalne źródła, autora i czas rewizji oraz zwięzłe zdarzenia techniczne. NORMa zachowuje odpowiedzialność za katalog, nakłady RMS, narzuty i ostateczny kosztorys. Utrzymaj rozdział logiki domenowej, formularzy i adapterów, aby przyszła integracja mogła wykorzystać obliczenia bez modyfikowania ich z powodu HTTP.

## Postęp

- [ ] T0 · Potwierdzone legalne referencje i zapisana realna ścieżka wymiany z NORMĄ.
- [ ] T1 · Przebieg przeglądarkowy od logowania do odczytu zapisanego przedmiaru.
- [ ] T2 · Dobór, ceny, korekty rewizyjne i pliki wynikowe.
- [ ] T3 · Celowane próby poprawności, bezpieczeństwa i przerwania obliczeń.
- [ ] T4 · Demonstracja przez HTTPS, próba przywrócenia oraz pomiar pracy operatora.

## Kontekst i orientacja

PLAN-01 v1.1 zawiera rozpoznanie bibliotek i danych. Do tej pory brak dowodu importu rzeczywistego pliku z Core na docelowym STANDARD. Historyczna próba ręcznego CSV w PRO 4.62 dała 2 133,00 PLN i wykazała problemy z tekstem oraz wierszami działów i sum. Harsz ma 9 stron, numerację do 128 i 121 kotwic znalezionych wąskim filtrem. Ręczny wzorzec każdej strony ustala mianownik. Międzywodzie i Lwówek są kandydatami na niezależne referencje. Pojedyncze zgodne zapisy podstaw nie potwierdzają wydania, technologii ani prawa użycia. Brak potwierdzonej porównywalnej ceny dla rzeczywistej pozycji Harsza.

Użyj `pdfplumber`, `openpyxl` z bezpiecznym odczytem XML, `RapidFuzz` oraz modułów standardowych `Decimal`, `csv` i `hashlib`. W istniejącym OPERIS loader hashuje bajty, a parser XLSX zależy od `CaseStore` i `data_only=True`. Skorzystaj ze wzorca kontroli źródeł. Przenoś fragment kodu wyłącznie wtedy, gdy jest samodzielny, licencja zezwala, a adaptacja jest krótsza od prostego użycia biblioteki.

Proponowana organizacja nowego repozytorium to główne `manage.py`, konfiguracja `config/settings.py`, kod w jednej aplikacji Django `estimate/`, w szczególności `estimate/domain.py` dla dopasowania i arytmetyki, `estimate/files.py` dla odczytu i projekcji, `estimate/models.py` i `estimate/views.py` dla zapisu i formularzy oraz `estimate/tests/` dla celowanych prób. Zależności przypnij w `requirements.txt`. Jeden `Dockerfile` i `.gcloudignore` opisują uruchomienie i zakres wysyłanego źródła. `README.md` zawiera uruchomienie, konfigurację, kopię i odtworzenie. Po zatwierdzeniu umieść ten ExecPlan w `docs/exec-plans/active/operis-estimate-core.md` i prowadź w nim postęp oraz krótkie wyniki prób.

## Plan prac i dowody przy etapach

### T0 · Dane i ścieżka NORMY

Potwierdź dostęp do docelowej generacji i wersji STANDARD, uprawnienie do użycia stanowiska, wersję katalogu i dostępny importer. Ustal legalny podzbiór podstaw obejmujący rzeczywiste roboty z próby oraz przynajmniej jedną porównywalną cenę, jeśli jest dostępna. Zapisz identyfikatory źródeł, hash, lokalizatory, wydania i ograniczenia licencji. Dokumenty i dane robocze trzymaj poza repozytorium i poza wysyłką do Cloud Run do czasu potwierdzenia praw obejmujących hosting. Użyj Harsza i niezależnej referencji w dozwolonym zakresie.

Wczytaj na stanowisku krótki ograniczony wzorzec CSV z polskimi znakami, pozycją własną, pełną podstawą, ułamkowym obmiarem i dwoma identycznie opisanymi wierszami. Zapisz i ponownie otwórz. Ustal kreator, kolumny, kodowanie, jednostki i dialekt. Przy problemie porównaj ten sam zestaw w CP1250 i UTF-8 z BOM w dostępnym kreatorze. Wynik ręcznej próby jest kandydatem do wdrożenia writera. Zgodność potwierdzi plik wygenerowany w T2/T4. Przy braku stanowiska zapisuj `PENDING` i kontynuuj pionowy przekrój bez deklaracji zweryfikowanego eksportu. Gdy CSV rzeczywiście nie wystarcza, otwórz decyzję o jednym lepiej udokumentowanym formacie po próbie. Wykonanie drugiego writera nie stanowi zadania MVP.

### T1 · Pionowy przekrój

Po zatwierdzeniu utwórz odrębne repozytorium. Zbuduj sesyjne logowanie, listę własnych kosztorysów, upload i widok wyniku. Na wejściu zapisuj hash, typ i identyfikator pliku, a w wyniku każdą pozycję z lokalizatorem, oryginałem i polami znormalizowanymi. ID pozycji z hasha i lokalizatora pozostaje stabilne w ramach danego wejścia i jego rewizji. Wzorcowy PDF odczytuj geometrycznie z kolumn Harsza, łącząc kontynuacje między stronami. Przy pewnej wartości weź końcowe `Razem` pozycji. Globalne sumy, działy, stopki i wiersze pomocnicze klasyfikuj oddzielnie. Nie deduplikuj rzeczywistych powtórzeń. Złożone jednostki, np. `100 m`, pozostają odrębne od `m`. Nie odgaduj obmiaru w razie sprzeczności, skanu lub niejednoznacznego zapisu.

Sprowadź odczyt PDF i wspólnej tabeli `Opis`, `Jednostka`, `Ilosc` z opcjonalną podstawą do jednego modelu. Do `Decimal` przekazuj leksykę ze źródła, w tym zapis liczby z bezpiecznie odczytanego XML skoroszytu, bez pośredniego zaokrąglenia w `float`. Jawny błąd pozycji ma lokalizator. Nieznany obszar ma granice wskazane w źródle i status niepewnego pokrycia. Przy braku pewnych granic przedmiaru pokaż diagnostykę i wstrzymaj wymianę. Gdy granice są znane, a część pozycji odpadła, eksport przedmiaru jest niepełny i pokazuje wykluczenia. Działający przekrój rozlicza ręczny wzorzec Harsza, pozwala otworzyć zapisany wynik po nowym logowaniu i nie wymaga ponownego odczytu dokumentu.

### T2 · Dobór, wycena, korekta i eksport

Dołącz wersjonowane źródła `refs.csv` i `prices.csv`. Dla podstawy sprawdzaj pełny kod i wariant, wydanie, jednostkę, zakres, materiał, wymiar i technologię. Kod z wejścia zachowuje informację o pochodzeniu. Twardy konflikt zostawia pozycję i oryginał, w polu wymiany podstawy pozostaje pusto. Dopasowanie automatyczne wymaga jednego uzasadnionego, zgodnego kandydata z dozwolonego zbioru. RapidFuzz pokazuje co najwyżej trzy wskazówki po odrzuceniu niedopasowanych kandydatów. Sugestia wymaga potwierdzenia. Rozbieżne wydanie, analogia lub krotność z niepewną semantyką mają jawne oznaczenie do kontroli przed odtworzeniem RMS.

Cenę przypisz z dowodu dla konkretnej roboty albo po pełnym kodzie i właściwym wydaniu lub udokumentowanej równoważności. Sprawdź okres, region, zakres, walutę, jednostkę i sposób rozliczenia. Jedna konwencja MVP to pełna cena roboty netto w PLN. Cena niedostępna lub nieporównywalna pozostaje pusta. Zero wymaga dowodu. `Decimal` zachowuje dokładną wartość źródłową, iloczyn zaokrągla się `ROUND_HALF_UP` do grosza na wierszu, po czym sumuje wiersze. Przy niepełnym pokryciu pokaż sumę i liczbę wycenionych pozycji. Brak danych nie jest równy wartości zerowej.

Formularz pozwala skorygować opis, obmiar, jednostkę i podstawę. Zatwierdzenie ceny dotyczy udokumentowanej pozycji lub sugestii z dowodem. Korekta zapisuje nową rewizję z aktorem, powodem i dowodem. Sprawdź oczekiwaną bieżącą rewizję przed zapisem, a przy zmianie wymiaru, jednostki lub kodu oceń ponownie podstawę i cenę. Brak potwierdzenia po zmianie usuwa ich poprzednią kwalifikację w nowej rewizji. Stare odczyty pozostają niezmienne. Korekta i projekcje korzystają z zapisanych danych, bez ponownego parsowania PDF.

Jeden writer NORMY generuje przedmiar z pliku Core i może dodać cenę wyłącznie po potwierdzeniu, że profil stanowiska interpretuje pełne ceny netto bez ponownego doliczania narzutów. Jeśli profil ceny nie przejdzie próby, robocza wycena pozostaje w XLSX, a CSV zawiera odrębnie kwalifikowany przedmiar. Przedmiar niepełny oznacz czytelnie w nazwie i widoku. Profil bez potwierdzenia może dać wyłącznie plik do kontrolowanej próby oznaczony `PROBA_`. Arkusz kontroli pokazuje pozycje, wyjątki, ceny, pochodzenie i sumy. Wygenerowany XLSX nie jest plikiem wymiany z NORMĄ. Dla liczb, których skala uniemożliwia bezstratny zapis liczbowy w XLSX, zachowaj ich dokładny zapis tekstowy i oznaczenie. Użyj jednego zapisanego wyniku do tworzenia wszystkich projekcji. Wymiana nie może przenieść kwalifikowanej ceny na niewłaściwy wiersz ani ominąć ograniczeń licencyjnych.

Gemini badaj tylko wtedy, gdy rzeczywiste wyjątki wykazują powtarzalny problem rankingu. Porównaj na tej samej zamrożonej próbce wersję deterministyczną i prostą zmianę kolejności istniejących kandydatów, mierząc liczbę prawidłowych wskazań w pierwszych trzech oraz ręczne korekty. Warunkiem włączenia jest co najmniej dwa dodatkowe trafienia na próbce co najmniej 20 ocenialnych pozycji, bez utraty dotychczasowych trafień i bez dopuszczenia twardego konfliktu. Wyślij tylko dozwolony zminimalizowany opis i ID kandydatów, z ograniczeniem czasu, żądań i wielkości odpowiedzi. Wynik spoza listy odrzuć. Sugestia wymaga decyzji człowieka i nigdy nie tworzy podstawy, ceny ani RMS. Brak zgody na przekazanie danych lub brak przewagi zamyka tę próbę bez adaptera. [Warunki Gemini API](https://aistudio.google.com/docs/terms)

### T3 · Poprawność, pliki i dostęp

Uruchamiaj przetwarzanie tylko dla zalogowanego właściciela zasobu. Autoryzację sprawdzaj po stronie serwera także dla bezpośredniego URL, korekty i pobrania. Django obsługuje sesje i CSRF. Skonfiguruj HTTPS, bezpieczne ciasteczka, zaufany host i ograniczenie prób logowania. Nie udostępniaj publicznej rejestracji, plików statycznych z uploadu ani administracji przez przeglądarkę.

Limit startowy to jeden plik w żądaniu, maksymalnie 20 MiB pliku i 24 MiB całego żądania, 100 stron PDF, 50 000 pozycji i 100 kolumn, z możliwością obniżenia po próbie pamięci. Sprawdź typ i strukturę na wejściu. Odrzucaj zaszyfrowany PDF, aktywną treść przeznaczoną do wykonania, makra i powiązania zewnętrzne XLSX, niebezpieczne ścieżki i duplikaty w archiwum, DTD i encje. Dla XLSX sprawdź także odczytane bajty, startowo maks. 1000 wpisów, 64 MiB łącznie po rozpakowaniu i 16 MiB na wpis. Odrzuć formułę w istotnym polu, chyba że określono i potwierdzono poprawną wartość w kontrolowanej korekcie. Tekst w XLSX zapisuj jako tekst. Wstrzymaj projekcję CSV, gdy bezpieczne odwzorowanie tekstu lub kodowania zmieniłoby jego treść w NORMIE. Robocze pliki mają generowane nazwy i są usuwane po przebiegu, także przy błędzie. Nie zapisuj ich na trwałej ścieżce kontenera. Limity są poniżej pułapu żądania HTTP/1 Cloud Run. Przy wyborze pamięci uwzględnij, że zapisy lokalne wliczają się do limitu instancji. [Limity Cloud Run](https://docs.cloud.google.com/run/quotas) · [OWASP File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

Całe obliczenie ma początkowy budżet 45 s od odebrania pliku, z limitem Cloud Run 90 s. Odczyt nieufnych plików jest prowadzony w krótkim procesie potomnym z limitem czasu i pamięci, który nadrzędny proces kończy i sprząta przed zwrotem błędu. Timeout HTTP nie zatrzymuje sam przetwarzania. Na początku obliczenia uzyskaj nieblokującą blokadę PostgreSQL w tej samej transakcji, która publikuje spójną rewizję. Drugi przebieg otrzymuje czytelny status zajętości. W razie przerwania wycofaj transakcję. Nie podejmuj publikacji po utracie połączenia, na którym uzyskano blokadę. Wystarczy bezpośrednie połączenie Neon z weryfikacją TLS. Unikalny token formularza importu pozwala odzyskać wynik ponowionego żądania po utracie odpowiedzi zamiast zapisywać duplikat. Korekta sprawdza aktualny numer rewizji. Gdy pomiary potwierdzą problem synchroniczności, najpierw podnieś uzasadniony limit z zachowaniem marginesu i zmierz ponownie. Osobny worker pozostaje poza zakresem bez odrębnej decyzji opartej na pomiarze. [Limit czasu Cloud Run](https://docs.cloud.google.com/run/docs/configuring/request-timeout) · [Blokady PostgreSQL](https://www.postgresql.org/docs/current/explicit-locking.html#ADVISORY-LOCKS) · [Połączenia z Neon](https://neon.com/docs/connect/connection-pooling)

### T4 · Demonstracja i pomiar pracy

Po potwierdzeniu uprawnień, lokalizacji danych i zaakceptowanego budżetu wdrożenia uruchom jeden serwis Cloud Run z dedykowaną demonstracyjną bazą Neon. Dopuść tylko dwa jawnie utworzone konta w Django. HTTP kieruj przez HTTPS usługi, a poświadczenia skonfiguruj jako sekrety, poza repozytorium, obrazem, logami i parametrami zawierającymi wartości. Skontroluj listę plików wysyłanych do budowy. Demo korzysta z danych syntetycznych lub wyraźnie dopuszczonych na tym środowisku. Przed użyciem potwierdź prawa do przechowywania pochodnych w bazie oraz przetwarzania plików w wybranym regionie.

Sprawdź w koncie Google limity, aktywację i sposób przypisania ewentualnego kredytu do projektu. Dokumentacja wskazuje 10 USD miesięcznego kredytu dla kwalifikującego się Google AI Pro po aktywacji korzyści. Subskrypcja i darmowy limit nie gwarantują zerowego kosztu. Przed demonstracją potwierdź rozliczanie Cloud Run, kompilacji, rejestru obrazów, transferu i ewentualnego Gemini. Używaj minimalnej konfiguracji usługi i monitoruj wykorzystanie Neon. Alert budżetowy służy do powiadomienia, a ewentualny dostępny limit wydatków sprawdź osobno. [Google AI Pro i kredyty](https://developers.google.com/profile/help/benefits?hl=en) · [Cloud Run pricing](https://cloud.google.com/run/pricing) · [Neon pricing](https://neon.com/pricing) · [Alerty budżetowe](https://docs.cloud.google.com/billing/docs/how-to/budgets)

Połącz się przez HTTPS, przejdź ścieżkę importu, korekty, zapisu, ponownego otwarcia i pobrania oraz sprawdź trwałość po ponownym uruchomieniu instancji. Na licencjonowanym stanowisku zastosuj dokładnie plik pobrany po korekcie. Zapisz dokument w NORMIE, otwórz ponownie i porównaj wiersze, pola, obmiary, jednostki, znaki, podstawy i ceny w zakresie deklarowanego profilu. Dla profilu cenowego wstępna próba obejmuje sumę 2 133,00 PLN i ułamek na granicy zaokrąglenia. Przy wyłącznie ilościowym profilu odnotuj, jak operator korzysta z arkusza wyceny do uzyskania tego samego wyniku. Brak próby STANDARD pozostawia wymianę `PENDING`. Jedna próba kopii i przywrócenia oraz jedna krótka weryfikacja dwóch kont wystarczą do demo. [Instrukcja importu CSV Athenasoft](https://ath.pl/pl-pl/pomoc/faq/id/2871/key/jak-zaimportowac-przedmiar-z-excela/n/2)

## Kroki wykonawcze

Po utworzeniu repozytorium uruchom poniższe polecenia z katalogu głównego w aktywnym środowisku Python i z ustawieniami wskazującymi wyłącznie na lokalną bazę testową PostgreSQL. Testy tworzą własną bazę tymczasową. T0 potwierdza wersje Pythona i bibliotek na Linuksie. Domyślnie kontynuuj zgodny zestaw z v1.1, bez zmiany stosu dla samej zmiany.

```bash
python -m pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py test estimate.tests
python manage.py runserver 127.0.0.1:8000
```

Migracje w czystej bazie kończą się kodem 0. Testy sprawdzają warunki z następnej sekcji, a `/login/` wyświetla formularz lokalnej instancji. Utwórz konta jednorazowo przez `python manage.py shell` i `get_user_model().objects.create_user(...)`, z podaniem hasła wyłącznie przez bezpieczny prompt. Chmurowa baza demo ma inne dane dostępowe. Przed pierwszym udostępnieniem wykonaj na niej kontrolowaną migrację z tego samego locka i ustaw jawny host aplikacji. `python manage.py check --deploy` z konfiguracją kandydata nie może zgłosić niezaadresowanej uwagi dotyczącej hostów, sesji, HTTPS lub debugowania.

Po uzyskaniu zgody i przygotowaniu usługi, testowej bazy oraz konfiguracji, uruchom przyszłe wdrożenie z katalogu przeznaczonego do przesłania. `PROJEKT_DEMO`, `REGION_DEMO` i `TOZSAMOSC_USLUGI` wskazują zatwierdzone zasoby demonstracyjne. Plik `cloudrun-demo.env.yaml` zawiera tylko niesekretne parametry, w tym dozwolony host. `estimate-demo-db` i `estimate-demo-django-key` to przykładowe nazwy przygotowanych sekretów w tym projekcie. Obraz uruchamia Gunicorn z jednym workerem aplikacji i dwoma wątkami, nasłuchując na `PORT`. Publicznie dostępny punkt HTTPS pokazuje tylko logowanie, a dostęp do danych wymaga sesji Django.

```bash
gcloud run deploy operis-estimate-core-demo --source . \
  --project "$PROJEKT_DEMO" --region "$REGION_DEMO" \
  --service-account "$TOZSAMOSC_USLUGI" --allow-unauthenticated \
  --min 0 --max 1 --concurrency 2 --cpu 1 --memory 1Gi --timeout 90s \
  --cpu-throttling --env-vars-file cloudrun-demo.env.yaml \
  --set-secrets 'DATABASE_URL=estimate-demo-db:1,DJANGO_SECRET_KEY=estimate-demo-django-key:1'
```

Oczekiwany wynik to adres HTTPS gotowej rewizji i chroniony przebieg z danymi demo. Zapisz zwięźle SHA źródła, rewizję i profil zasobów. Budowa z `--source` używa Cloud Build i Artifact Registry, więc przy zamknięciu demonstracji uwzględnij także zasoby budowy w przeglądzie kosztów. [Wdrożenie ze źródła](https://docs.cloud.google.com/run/docs/deploying-source-code) · [Referencja gcloud run deploy](https://docs.cloud.google.com/sdk/gcloud/reference/run/deploy) · [Sekrety Cloud Run](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

## Odbiór i reguła zakończenia

1. **Rzeczywisty przedmiar i liczby.** Każda pozycja ręcznego wzorca Harsza jest rozliczona raz jako poprawna lub zlokalizowany wyjątek. Zero cichych pominięć, pozycji widmowych i pliku pozornie pełnego. Na dozwolonych danych sprawdź prawidłowy i konfliktowy dobór podstawy, cenę z dowodem oraz poprawną odmowę przy braku ceny. Syntetyka `8,40 × 120`, `5 × 85`, `1 × 700` daje 2 133,00 PLN. Sprawdź połowę grosza, odliczenie i różnicę między brakiem ceny a udokumentowanym zerem.
2. **Korekta i trwałość.** Zmień cechę unieważniającą podstawę i cenę. Sprawdź nową kwalifikację, osobne rewizje, otwarcie po nowym logowaniu i pobranie z zapisanego wyniku. Jeden autor widzi własny kosztorys, drugi nie uzyska go przez zmianę URL. Anonim nie odczytuje żadnego pliku i nie może go wgrać. Odrzuć niedozwolony lub za duży plik i zademonstruj kontrolowany timeout pozostawiający poprzednią rewizję. Jedno równoległe zlecenie dostaje komunikat zajętości, a ponowienie zatwierdzonego formularza nie tworzy duplikatu.
3. **Przebieg w NORMIE.** Po korekcie w przeglądarce przenieś pobrany plik do docelowego STANDARD, zapisz, otwórz i skontroluj pola, wartości i sumy. Przy dopuszczonej cenie sprawdź także narzuty, VAT i liczbę po zaokrągleniu. Zweryfikuj XLSX poza serwerem. Historyczny import z PRO ani test ręcznego CSV nie zastępują tej próby.
4. **Czas, host i kopia.** Na tym samym rzeczywistym przedmiarze i stanowisku zmierz obie metody od otwarcia wejścia do równie sprawdzonego wyniku, z konfiguracją, korektą i importem. Odbiór użytkowy wymaga krótszego aktywnego czasu w Core. Przy granicznej różnicy powtórz próbę na drugim dozwolonym przedmiarze. Na Cloud Run zapisz czas żądania i szczyt pamięci dla rzeczywistej próby, bez load testu dziesięciu użytkowników. Sprawdź działanie po restarcie i odtworzenie kopii do oddzielnej bazy.

**Stop rule.** Zakończ po poprawnym, szybszym przebiegu przeglądarka → przedmiar → korekta → zapis → NORMa i działającym odtworzeniu. Dodatkowy format, infrastruktura, rozbudowa interfejsu i Gemini nie przedłużają implementacji bez wykazanego problemu. Jeżeli brakuje porównywalnej ceny albo dowodu z docelowego STANDARD, opisz demo i dokładny zakres oczekujący. Takie demo nie rozstrzyga jeszcze pełnego kryterium sukcesu.

## Odzyskiwanie i ponowienia

Przy przerwaniu importu pozostaje poprzedni zapis. Ponowienie używa identyfikatora żądania powiązanego z kontem. Konflikt rewizji wymaga odświeżenia formularza przed ponowną korektą. Powrót do poprzedniego wyniku polega na otwarciu poprzedniej rewizji. Zmiany schematu poprzedza dump. Przy problemie z demonstracją przywróć zgodną rewizję obrazu i bazy. Nie cofaj samego obrazu, jeśli migracja zmieniła kontrakt bazy w sposób niezgodny wstecz.

Operator wykonuje prostą kopię przed zmianami i w uzgodnionym rytmie użytkowania, przykładowo pod koniec dnia z nowymi kosztorysami. Użyj `pg_dump` i `pg_restore` przez bezpośrednie połączenie, zapisując kopię w zatwierdzonej, szyfrowanej lokalizacji poza bazą. `PGSERVICE` wskazuje wpis usługi z prywatnej konfiguracji PostgreSQL. `BACKUP_FILE` wskazuje zaszyfrowaną lokalizację roboczą, a `operis_restore_test` wskazuje wyłącznie osobną pustą bazę do próby. Dane dostępowe pozostają w prywatnej konfiguracji i nie występują w poleceniach. [Dokumentacja zrzutu PostgreSQL](https://www.postgresql.org/docs/current/backup-dump.html)

```bash
pg_dump --format=custom --no-owner --no-acl --file "$BACKUP_FILE"
pg_restore --exit-on-error --no-owner --no-acl \
  --dbname 'service=operis_restore_test' "$BACKUP_FILE"
```

Odtworzenie jest zaliczone, gdy przeglądarka otwiera odtworzoną rewizję i generuje zgodny wynik dla uprawnionego konta, a drugie konto nadal otrzymuje odmowę. Przed udostępnieniem odtworzonej instancji unieważnij przywrócone sesje i uwzględnij cofnięcia uprawnień od czasu kopii.

## Ustalenia w trakcie, dziennik decyzji i wynik

**Ustalenia w trakcie.**

- 2026-12-15 · T0 · `PENDING` — nie potwierdzono legalnego zbioru referencji i cen ani dostępu do licencjonowanego STANDARD. Proces NORMy nie działa, a lokalnie brak narzędzi `gcloud` i `psql`. Sprawdzenie nazw plików w dostępnych katalogach nie wykazało próbek Harsza, Międzywodzia ani Lwówka ani `refs.csv`/`prices.csv`. Kontynuuję lokalny pionowy przekrój bez danych katalogowych, cen i deklaracji zgodności z NORMĄ. Warunek wznowienia: udostępnienie dopuszczonych źródeł oraz docelowego stanowiska i licencji STANDARD.
- 2026-12-15 · Repozytorium · prywatne `kuzminski/operis-estimate-core`, `main`: kod startowy `e3e2491`, dokumentacja początkowego pushu `d04a6aa`. Stare repo OPERIS ma niezwiązane zmiany robocze i jest tylko źródłem do odczytu. Wykorzystuję wyłącznie wzorzec SHA-256 z `reference_data.read_bytes`; istniejącego mostu XLSX nie przenoszę, bo zależy od `CaseStore` i konwertuje liczby przez `float`.
- 2026-12-15 · T1–T3 · `PARTIAL` · `CHG-REF-001` — wdrożono aplikację Django, import PDF/XLSX/CSV z pozycjami i lokalizatorami, rewizje, korekty z ponownym potwierdzeniem podstawy po zmianie opisu, ładowanie wersjonowanych CSV ze śladem licencji, konserwatywne dopasowanie i wycenę `Decimal`, XLSX kontroli oraz CSV `PROBA_`. Lokalna weryfikacja: 33 celowane testy, `check --deploy` bez uwag, `makemigrations --check --dry-run` bez brakujących migracji, `migrate --noinput` zakończone kodem 0, `pip check` bez konfliktów, lokalny `GET /login/` zwrócił 200. Testy używają wyłącznie syntetycznych podstaw i cen. Wymagania wynikające z rzeczywistego Harsza, dozwolonych źródeł, PostgreSQL, Linuksa i docelowego STANDARD pozostają `PENDING`.
- 2026-12-15 · T4 · `PENDING` — lokalny endpoint logowania działa po HTTP w trybie deweloperskim. Brak uwierzytelnionego Google Cloud CLI/projektu, bazy PostgreSQL oraz dostępu do docelowej NORMY blokuje HTTPS demo, próbę odtworzenia PostgreSQL i import do STANDARD.
- 2026-12-15 · Finalizacja · punkt odniesienia `d04a6aa` był czysty i zgodny z `origin/main`; `d04a6aa` jest bezpośrednim potomkiem `e3e2491`. Celowany przegląd obliczeń, integralności, autoryzacji, uploadu, PostgreSQL i Cloud Run wykazał jeden błąd wyboru ceny przy równoważnych zapisach kodu/wydania/jednostki. Poprawiono listę opcji i walidację po stronie serwera. Lokalnie: 33/33 testy, `check --deploy` bez uwag z losowym kluczem testowym i skonfigurowanym hostem, brak brakujących migracji, `pip check` czysty; syntetyczne CSV przeszły walidację (3 podstawy, 3 ceny, suma 2 133,00 PLN). Rzeczywisty PostgreSQL, Cloud Run, backup/restore i NORMa pozostają `PENDING` bez narzędzi/poświadczeń. Dołączono zestaw syntetyczny i jedną instrukcję właściciela w `docs/FINALIZACJA_DEMO.md`.
- 2026-12-15 · Dostęp Cloud Shell · Cloud Shell uruchomiony; `gcloud` ma aktywne uwierzytelnienie, lecz nie ustawiono projektu. Widocznych jest kilka projektów — nie wybieram żadnego bez wskazania właściciela. `psql`, `pg_dump`, `pg_restore` są dostępne w wersji 16.16. Zmienne `DATABASE_URL` i `NEON_DIRECT_URL` nie są ustawione; realny test PostgreSQL i backup/restore nadal `PENDING` do czasu podania połączenia Neon i wybranego projektu. Nie utworzono zasobów.

**Decyzja projektowa.** v1.2 przyjmuje dwa odrębne konta, transakcyjny zapis synchroniczny, trwałość danych w jednym PostgreSQL, CSV jako pierwszy wariant wymiany i demonstrację na jednym serwisie Cloud Run. To decyzje minimalizacji z dyrektywy właściciela. Aktualizują w v1.1 wymagania worker/Compose, 10 użytkowników, wieloprofilowe AI i wielopoziomowy audyt. Bezpieczeństwo uploadu, dokładność obliczeń, identyfikowalność źródeł, kontrola profilu NORMY oraz bezpieczne zasady korekt pozostają kryteriami odbioru.

**Wynik i retrospektywa.** Do uzupełnienia po demonstracji. Zapisz w tym samym pliku czas obu metod, zweryfikowany profil NORMY, stan dozwolonych danych, wynik odtworzenia oraz ewentualny konkretny problem uzasadniający dalszą pracę.

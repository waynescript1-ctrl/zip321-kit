# zip321-kit: әзірлеушілерге арналған мысалдар (қазақша)

English: [README.md](../README.md). Русский: [SDK_EXAMPLES.ru.md](SDK_EXAMPLES.ru.md).

Барлық команда желісіз және кілтсіз жұмыс істейді. Python 3.11+, тәуелділік жоқ. Қате туралы
хабарлар қазақша: `--lang kk`.

## 1. Төлем сілтемесін тексеру

```sh
python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang kk
```

Шығу коды 1 және түсіндірме: `%30` — кодталған `0`; адам 1 ZEC деп оқиды, ал алдымен декодтайтын
парсер 10 ZEC деп оқиды. kit мұндай сілтемені қабылдамайды.

## 2. Python-да сілтеме мен QR-код жасау

```python
from zip321 import Payment, build, parse, Zip321Error

uri = build(Payment("ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez",
                    amount_zat=10_000_000, memo="Тапсырыс 42"))
req = parse(uri, network="test")          # қате болса: Zip321Error(code, detail, param)
print(req.payments[0].amount_zec)         # 0.1
```

## 3. Өз парсеріңізді тексеру (кез келген тілде)

Адаптер stdin-нен бір сілтеме оқиды да, бір жол JSON шығарады:
`{"ok": false}` немесе `{"ok": true, "payments": [{"index": 0, "address": "...", "amount_zat": "10000000"}]}`.

```sh
python -m zip321 conformance -- node adapters/naive_adapter.mjs   # мысал: асығыс жазылған парсер
python -m zip321 conformance -- node my_adapter.mjs               # сіздің парсеріңіз
```

Үлгілер: [`adapters/naive_adapter.mjs`](../adapters/naive_adapter.mjs) (`naiveParse()` орнына өз
парсеріңізді шақырыңыз) және [`adapters/python_adapter.py`](../adapters/python_adapter.py). 147 вектор,
әрқайсысының себебі бір жолмен жазылған.

## 4. Сілтемені шотпен салыстыру

```sh
python -m zip321 check-invoice "<zcash: сілтеме>" --invoice docs/invoice-example.json --lang kk
```

0 — сәйкес, 1 — айырмашылық бар (сома, артық алушы, түсіп қалған нөл), 2 — шот оқылмайды.

## 5. Логтар мен қолдау хаттарынан кілттер мен seed-фразаларды табу

```sh
python -m zip321 scan logs/ support-ticket.txt
python -m zip321 privacy "<zcash: сілтеме>"    # сілтемеден не көрінеді, блокчейнде не көрінеді
```

`scan` BIP 39 seed-фразасын, жұмсау кілтін, WIF немесе қарау кілтін тапса, 1 қайтарады; құпияның өзі
басылмайды. Логтардағы сілтемелер мен мекенжайлар құпиялылықтың ағуы ретінде көрсетіледі
(`--strict` — оларда да код 1).

## 6. WalletConnect (Zcash Wallet Adapter)

```sh
python -m zip321 walletconnect "zcash:zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn?amount=0.1"
```

Әмиянға арналған `zcash_transfer` сұрауын шығарады. Бір `zcash_transfer` жеткізе алмайтын сілтемелер
(бірнеше алушы, `amount=1%30`, тестнет мекенжайы, бинарлық memo) әмиянға жетпей тұрып қабылданбайды.

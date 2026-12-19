# zip321-kit: примеры для разработчиков (русский)

English: [README.md](../README.md). Қазақша: [SDK_EXAMPLES.kk.md](SDK_EXAMPLES.kk.md).

Все команды работают без сети и без ключей. Python 3.11+, зависимостей нет. Сообщения об ошибках
по-русски: `--lang ru`.

## 1. Проверить платёжную ссылку

```sh
python -m zip321 lint "zcash:tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1%30" --lang ru
```

Код выхода 1 и объяснение: `%30` — это закодированный `0`; человек читает 1 ZEC, а парсер, который
сначала декодирует, читает 10 ZEC. Такую ссылку kit отклоняет.

## 2. Создать ссылку и QR-код из Python

```python
from zip321 import Payment, build, parse, Zip321Error

uri = build(Payment("ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez",
                    amount_zat=10_000_000, memo="Заказ 42"))
req = parse(uri, network="test")          # при ошибке: Zip321Error(code, detail, param)
print(req.payments[0].amount_zec)         # 0.1
```

## 3. Проверить свой парсер (любой язык)

Адаптер читает одну ссылку из stdin и печатает одну строку JSON:
`{"ok": false}` или `{"ok": true, "payments": [{"index": 0, "address": "...", "amount_zat": "10000000"}]}`.

```sh
python -m zip321 conformance -- node adapters/naive_adapter.mjs   # пример: парсер «на скорую руку»
python -m zip321 conformance -- node my_adapter.mjs               # ваш парсер
```

Шаблоны: [`adapters/naive_adapter.mjs`](../adapters/naive_adapter.mjs) (замените `naiveParse()` вызовом
своего парсера) и [`adapters/python_adapter.py`](../adapters/python_adapter.py). 147 векторов, у каждого
причина в одну строку.

## 4. Сравнить ссылку со счётом

```sh
python -m zip321 check-invoice "<ссылка zcash:>" --invoice docs/invoice-example.json --lang ru
```

0 — совпадает, 1 — отличается (сумма, лишний получатель, пропущенный ноль), 2 — счёт не читается.

## 5. Найти ключи и seed-фразы в логах и обращениях в поддержку

```sh
python -m zip321 scan logs/ support-ticket.txt
python -m zip321 privacy "<ссылка zcash:>"     # что видно по ссылке и что видно в блокчейне
```

`scan` возвращает 1, если нашёл seed-фразу BIP 39, ключ траты, WIF или ключ просмотра; сам секрет не
печатается. Ссылки и адреса в логах показываются как утечки приватности (`--strict` — тоже код 1).

## 6. WalletConnect (Zcash Wallet Adapter)

```sh
python -m zip321 walletconnect "zcash:zs1mrhc9y7jdh5r9ece8u5khgvj9kg0zgkxzdduyv0whkg7lkcrkx5xqem3e48avjq9wn2rukydkwn?amount=0.1"
```

Печатает запрос `zcash_transfer` для кошелька. Ссылки, которые один `zcash_transfer` не передаст
(несколько получателей, `amount=1%30`, адрес тестовой сети, бинарный memo), отклоняются до кошелька.

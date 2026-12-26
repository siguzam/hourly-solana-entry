[![Bounty](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2) [![Rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/siguzam/hourly-solana-entry/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2) [![Reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/siguzam/hourly-solana-entry/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2)

# Hourly Solana Paper Trading Bot

Entry ini adalah bot paper-trading deterministik untuk make.fun Hourly Solana Trading Bot Sprint. Bot hanya mengolah data bar yang diterima dan tidak menggunakan uang nyata.

## Strategi

Pada kesempatan trading pertama, bot membentuk starter basket dari simbol yang memiliki bar, dengan bobot dasar 11% equity per simbol. Jika riwayat warmup memadai, return 12 jam positif/negatif mengubah bobot menjadi 13%/8%. Setiap 12 bar tradable, bot memberi peringkat memakai kombinasi return 6 jam dan 24 jam dikurangi penalti volatilitas 24 jam. Lima skor positif tertinggi menjadi target dengan bobot bertingkat. Median return 12 jam mengatur skala bobot lewat breadth gate.

## Guardrail

Bot long-only tanpa leverage, menghormati batas posisi dan order per bar, membatasi posisi baru ke paling banyak 24% equity, memakai deadband untuk mengurangi churn, dan mengamati cooldown setelah stop. Stop biaya dan trailing stop diperiksa setiap bar. Probe kecil menjaga minimum aktivitas trade jika fill masih kurang; setelah bar tradable ke-70 hanya exit risiko yang dipertimbangkan.

## Menjalankan

```sh
python3 main.py
```

Program membaca NDJSON dari stdin dan menulis satu reply NDJSON untuk setiap batch.

## Protokol dan verifikasi

Bot menerima hello `agent-fun/bars-replay/v1` tanpa membalasnya, lalu menerima batch berurutan. Nilai harga, kuantitas, dan uang tetap berupa integer berskala sesuai metadata hello; riwayat close disimpan per simbol. Batch selama `warmup_bars` menghasilkan `orders` kosong, sedangkan setiap batch berikutnya menghasilkan satu objek reply dengan `seq` yang sama. Pesan `done` mengakhiri proses tanpa reply. Bar kosong diabaikan.

Keputusan hanya memakai bar dan akun yang sudah diterima, dan pemrosesan simbol selalu diurutkan secara alfabetis. Bot tidak memakai network, randomness, atau clock. Smoke check dapat mengirim hello, beberapa batch sintetis, dan done melalui stdin lalu menghitung jumlah baris reply; jumlahnya harus sama dengan jumlah batch.

Entry ini ditujukan untuk replay bars-forward-72h dan penilaian net PnL terhadap buy-and-hold. Starter basket mengurangi cash drag awal; rotasi, biaya transaksi, dan batas risiko tetap dapat membuat hasil aktual bergantung pada data replay.

Bounty: https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2

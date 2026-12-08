ARCHA MINI APP - ISHGA TUSHIRISH

1. config.txt ga BOT_TOKEN ni yozing.
2. HTTPS manzil oling (Telegram mini app faqat https bilan ishlaydi).
   Sinash uchun eng oson yo'l (bepul):
   a) "cloudflared" dasturini Cloudflare saytidan yuklab o'rnating.
   b) Alohida terminalda:  cloudflared tunnel --url http://localhost:8080
   c) Chiqqan https://....trycloudflare.com manzilni WEBAPP_URL ga yozing.
   Diqqat: bu manzil har safar o'zgaradi. Doimiy ishlatish uchun domen + VPS kerak.
3. Shu papkada:  python server.py      (Python 3.9 yoki yangiroq)
4. Botga /id yozing, raqamni ADMIN_ID ga qo'ying va qayta ishga tushiring.
5. Botga /start yozing va "Archani ochish" tugmasini bosing.

Admin savollarni mini appdagi ⚙️ tugmasi yoki botdagi /admin orqali qo'shadi.
Eski botni (bot.py) bir vaqtda ishga tushirmang: faqat server.py ishlasin.

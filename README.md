# AnwarHub Bot

Telegram bot built with Python, SQLite and the Gemini API. It chats with users through Gemini and collects registration data (name, subject, study time) to match people looking for a study or work partner.

## Features
- `/start`, `/register`, `/match`, `/cancel` commands
- Registration flow with ConversationHandler
- SQLite storage (`anwarhub.db`)
- Gemini model auto-discovery and AI chat replies

## Setup
```bash
pip install -r requirements.txt
export GEMINI_API_KEY="your-key"
export TELEGRAM_TOKEN="your-token"
python bot.py
```
Never commit your keys. They are read from environment variables.

## Stack
Python, python-telegram-bot, SQLite, Gemini API

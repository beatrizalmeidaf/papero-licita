"""O produto conta os dias pelo horário de Brasília; os testes também, onde quer que rodem."""

import os
import time

os.environ["TZ"] = "America/Sao_Paulo"
time.tzset()

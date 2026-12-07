# Imágenes del backend

- `logo-bctech.png`: logo de BuenChollo Tech para la tarjeta de oferta de Telegram
  (`telegram/application/deal_card.py`). **Provisional**: sacado de una captura y
  ampliado. Sustituir por el logo original en alta resolución (mismo nombre, PNG con
  transparencia); la tarjeta lo escala a 340 px de ancho.
- `blog_cover_refs/*.jpg`: dos portadas publicadas del blog que el publicador automático
  pasa como referencia de estilo al generar una portada con IA
  (`blog_autopublish/infrastructure/openai_cover_generator.py`). Cambiarlas cambia la
  estética de las portadas generadas.

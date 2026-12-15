# Revisión ciega de color fotográfico

Una IA revisó las 500 miniaturas locales de `tint/tasks.csv` sin intervención humana. Las examinó en diez hojas de contacto de 50 imágenes identificadas por posición, amplió 41 casos y repasó ambos grupos de decisiones. No utilizó métricas de píxel, nombres originales, etiquetas ni predicciones externas.

Asignó `1` cuando la fotografía mostraba color real inequívoco en cualquier parte de la escena, incluso con la torre blanca. Asignó `0` a imágenes monocromas, grises, sepia o teñidas, postales coloreadas, mapas, dibujos y casos dudosos. La lectura se limita a lo visible en la miniatura.

De 500 imágenes, **434** mostraron color inequívoco y **66** quedaron en `0`. Se verificaron la identidad y el orden de las 500 filas contra el listado original.

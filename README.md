# Transcriptor Local

Primera version de la interfaz estable del transcriptor local.

## Ejecutar

1. Tener Python 3.11 o posterior instalado.
2. Abrir una terminal en esta carpeta.
3. Ejecutar `python Traductor.py`.

No requiere paquetes adicionales para mostrar la interfaz.

Los archivos `assets/transcriptor_logo.png` y
`assets/transcriptor_icono.ico` deben permanecer junto al programa. PyInstaller
debe incluir esa carpeta al generar el ejecutable.

La imagen animada del modo En vivo se carga desde
`assets/pareja_recorte_2.png`. Si no existe, se intenta cargar
`assets/pareja_recorte_1.png`; si falta también, se muestra la ilustración
interna de respaldo.

## Instalacion del motor

Ejecuta `INSTALAR_DEPENDENCIAS.bat` una vez y luego abre `EJECUTAR.bat` para
iniciar la aplicacion. La primera transcripcion descarga el modelo Whisper
Medium; las siguientes ejecuciones reutilizan la copia local.

## Funciones

- Ventana unica con modos **Archivo** y **En vivo**.
- Selector de audio y zona visual preparada para arrastrar archivos.
- Selector de carpeta de salida.
- Barra, porcentaje y estados de progreso.
- Persona animada durante la escucha.
- Vista previa editable.
- Guardado manual en TXT UTF-8.
- Convencion `[Ilegible]` visible desde la interfaz.
- Selector de microfono y controles iniciar, pausar, continuar y finalizar.

## Nota

El arrastre nativo queda pendiente; el selector de archivos ya funciona. El
modelo se ejecuta inicialmente en CPU con cuantizacion INT8 para maximizar la
compatibilidad entre equipos Windows.

La interfaz mantiene la misma estructura al cambiar de modo; solo cambia el
panel central de trabajo.

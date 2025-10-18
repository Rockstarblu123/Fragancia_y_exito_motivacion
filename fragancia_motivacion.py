import os
import sys
from dotenv import load_dotenv
import openai
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import io # Para manejar imágenes en memoria
import textwrap # Para dividir el texto en líneas

# cargar variables de entorno desde .env
load_dotenv(override=True)

# configuración de credenciales y tokens
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY")
if not OPENROUTER_API_KEY:
    print("Error: OPENROUTER_API_KEY no configurada en .env. Saliendo.")
    sys.exit(1)

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_BOT_TOKEN:
    print("Error: TELEGRAM_BOT_TOKEN no configurado en .env. Saliendo.")
    sys.exit(1)

# Configuración de OpenRouter
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/"
# Elige el nombre EXACTO del modelo gratuito que encontraste en OpenRouter.ai/models
# asegúrate de que el modelo sea bueno para generar frases cortas
MODELO_IA = "deepseek/deepseek-chat-v3-0324:free" # O "deepseek/deepseek-chat-v3-0324:free" si prefieres

# configurar la librería openai para usar OpenRouter
openai.base_url = OPENROUTER_BASE_URL
openai.api_key = OPENROUTER_API_KEY

# cargar el contexto del negocio desde .env
BUSINESS_CONTEXT = os.environ.get("BUSINESS_PROMPT", "Eres un asistente de IA genérico.")
print(f"DEBUG: Contexto del negocio cargado (primeros 100 caracteres):\n{BUSINESS_CONTEXT[:100]}...")

# diccionario para almacenar el historial de conversación por cada usuario de Telegram
conversation_history = {}

# función para interactuar con la IA
async def obtener_respuesta_ia(user_id, message_text):
    print(f"DEBUG IA: Recibido mensaje para IA de {user_id}: {message_text}")

    if user_id not in conversation_history:
        conversation_history[user_id] = []

    messages_for_ai = [{"role": "system", "content": BUSINESS_CONTEXT}]
    messages_for_ai.extend(conversation_history[user_id])
    messages_for_ai.append({"role": "user", "content": message_text})

    try:
        response = openai.chat.completions.create(
            model=MODELO_IA,
            messages=messages_for_ai,
            max_tokens=50 #limita la longitud de la frase para que sea corta
        )
        ai_response_content = response.choices[0].message.content.strip() # elimina espacios en blanco extra
        print(f"DEBUG IA: Respuesta de IA para {user_id}: '{ai_response_content}'")

        # añadir al historial (opcional si solo quieres frases y no conversación larga)
        conversation_history[user_id].append({"role": "user", "content": message_text})
        conversation_history[user_id].append({"role": "assistant", "content": ai_response_content})

        return ai_response_content
    except Exception as e:
        print(f"ERROR IA: Fallo al obtener respuesta de IA para {user_id}: {e}")
        return "Lo siento, no pude generar una frase en este momento."

# función para procesar la imagen
async def process_image(image_bytes: bytes, text_overlay: str) -> io.BytesIO:
    """
    Procesa una imagen para aplicar filtro oscuro, añadir texto y ajustar a resolución de Instagram.
    Args:
        image_bytes: Contenido binario de la imagen.
        text_overlay: La frase motivadora a añadir.
    Returns:
        Un objeto BytesIO que contiene la imagen procesada en formato PNG.
    """
    try:
        print("DEBUG IMAGEN: Iniciando procesamiento de imagen.")
        # abrir la imagen desde bytes
        img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
        print(f"DEBUG IMAGEN: Imagen original cargada. Dimensiones: {img.size}")

        # resolución de historia de instagram
        # creamos un lienzo negro con la resolución deseada
        insta_width, insta_height = 1080, 1920
        story_canvas = Image.new("RGBA", (insta_width, insta_height), (0, 0, 0, 255)) # fondo negro
        print(f"DEBUG IMAGEN: Lienzo de historia creado: {insta_width}x{insta_height}")

        # redimensionar y centrar la imagen original en el lienzo de la historia
        img_aspect_ratio = img.width / img.height
        canvas_aspect_ratio = insta_width / insta_height

        if img_aspect_ratio > canvas_aspect_ratio:
            # la imagen es más ancha que la historia, ajustar por alto
            new_height = insta_height
            new_width = int(img_aspect_ratio * new_height)
        else:
            # la imagen es más alta que la historia, ajustar por ancho
            new_width = insta_width
            new_height = int(new_width / img_aspect_ratio)

        # redimensionar la imagen para que encaje o cubra el canvas
        img_resized = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        print(f"DEBUG IMAGEN: Imagen redimensionada a: {new_width}x{new_height}")

        # pegar la imagen redimensionada en el centro del lienzo de la historia
        x_offset = (insta_width - new_width) // 2
        y_offset = (insta_height - new_height) // 2
        story_canvas.paste(img_resized, (x_offset, y_offset))
        print("DEBUG IMAGEN: Imagen pegada en el lienzo.")

        # aplicar filtro oscuro (capa semi-transparente)
        dark_overlay = Image.new("RGBA", story_canvas.size, (0, 0, 0, int(255 * 0.595))) # 59.5% de opacidad para el filtro
        story_canvas = Image.alpha_composite(story_canvas, dark_overlay)
        print("DEBUG IMAGEN: Filtro oscuro aplicado.")

        # añadir texto motivador
        draw = ImageDraw.Draw(story_canvas)
        
        # lógica mejorada para cargar la fuente
        font_path_to_use = None
        try:
            # primero intentar con Alice-Regular.ttf en la misma carpeta
            base_font_path = os.path.join(os.path.dirname(__file__), 'Alice-Regular.ttf')
            _ = ImageFont.truetype(base_font_path, 10) # prueba si la fuente se carga
            font_path_to_use = base_font_path
            print("DEBUG FONT: Alice-Regular.ttf cargada exitosamente.")
        except IOError:
            print("ADVERTENCIA: No se encontró Alice-Regular.ttf. Intentando con Arial.ttf.")
            try:
                # intentar con Arial.ttf como alternativa (puede no estar en todos los sistemas)
                _ = ImageFont.truetype("arial.ttf", 10) # prueba si Arial se carga
                font_path_to_use = "arial.ttf"
                print("DEBUG FONT: Arial.ttf cargada exitosamente.")
            except IOError:
                print("ADVERTENCIA: No se encontró Arial.ttf. Usando la fuente predeterminada de Pillow.")
                font_path_to_use = None # Indica que se debe usar load_default()
        
        # dividir el texto en líneas para que quepa en el ancho
        max_text_width_pixels = int(insta_width * 0.8) # 80% del ancho de la historia

        # Función para ajustar el tamaño de la fuente y envolver el texto
        def get_wrapped_text_and_font_size(text, max_width_pixels, max_font_size, min_font_size, drawer_context, font_fallback_path, canvas_height):
            current_font_size = max_font_size
            wrapped_lines = []
            final_font = None

            while current_font_size >= min_font_size:
                font_to_use_in_loop = None
                try:
                    if font_fallback_path:
                        font_to_use_in_loop = ImageFont.truetype(font_fallback_path, current_font_size)
                    else: # si no hay ruta específica, usa la predeterminada de Pillow
                        font_to_use_in_loop = ImageFont.load_default()
                except IOError:
                    font_to_use_in_loop = ImageFont.load_default() # fallback absoluto si la fuente con ruta falla

                current_font = font_to_use_in_loop
                
                # estimamos el ancho promedio de un carácter para textwrap.wrap
                # cadena de texto común para una mejor estimación y textbbox para precisión
                test_string_for_width = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz 0123456789"
                bbox_test = drawer_context.textbbox((0,0), test_string_for_width, font=current_font)
                test_string_pixel_width = bbox_test[2] - bbox_test[0]
                
                # Evitar división por cero
                avg_char_width = test_string_pixel_width / len(test_string_for_width) if len(test_string_for_width) > 0 else (current_font_size / 2)

                # Calcular el número estimado de caracteres por línea
                # Se resta un pequeño buffer para evitar que el texto quede demasiado apretado al límite
                estimated_chars_per_line = int(max_width_pixels / avg_char_width) - 2
                if estimated_chars_per_line < 1: # Asegurar que sea al menos 1 carácter por línea
                    estimated_chars_per_line = 1

                temp_wrapped_lines = []
                for paragraph in text.split('\n'): # Permite saltos de línea explícitos en el texto de entrada
                    # textwrap.wrap maneja automáticamente los saltos de palabra y mantiene los espacios
                    wrapped_paragraph = textwrap.wrap(paragraph, width=estimated_chars_per_line)
                    temp_wrapped_lines.extend(wrapped_paragraph)

                # Calcular el alto total real y el ancho máximo en píxeles del texto envuelto
                total_pixel_height = 0
                max_actual_pixel_width = 0
                for line in temp_wrapped_lines:
                    line_bbox = drawer_context.textbbox((0,0), line, font=current_font)
                    total_pixel_height += (line_bbox[3] - line_bbox[1]) # Alto de la línea
                    max_actual_pixel_width = max(max_actual_pixel_width, (line_bbox[2] - line_bbox[0])) # Ancho de la línea

                # Comprobar si el texto envuelto cabe dentro de las restricciones de píxeles
                # 0.7 es el porcentaje de insta_height para el texto, según tu código original
                if max_actual_pixel_width <= max_width_pixels and total_pixel_height < canvas_height * 0.7:
                    wrapped_lines = temp_wrapped_lines
                    final_font = current_font
                    break # Se encontró un tamaño de fuente que encaja

                current_font_size -= 2 # Disminuir el tamaño de la fuente y probar de nuevo

            # Si el bucle termina y no se encontró una fuente que encaje, usar la más pequeña
            if not final_font:
                try:
                    if font_fallback_path:
                        final_font = ImageFont.truetype(font_fallback_path, min_font_size)
                    else:
                        final_font = ImageFont.load_default()
                except IOError:
                    final_font = ImageFont.load_default() # Último recurso si las rutas fallan

                # Re-envolver con la fuente más pequeña si no se encontró un ajuste antes
                # Recalcular chars_per_line con la fuente final
                test_string_for_width = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz 0123456789"
                bbox_test = drawer_context.textbbox((0,0), test_string_for_width, font=final_font)
                test_string_pixel_width = bbox_test[2] - bbox_test[0]
                avg_char_width = test_string_pixel_width / len(test_string_for_width) if len(test_string_for_width) > 0 else (min_font_size / 2)
                estimated_chars_per_line = int(max_width_pixels / avg_char_width) - 2
                if estimated_chars_per_line < 1:
                    estimated_chars_per_line = 1
                wrapped_lines = textwrap.wrap(text, width=estimated_chars_per_line)

            return wrapped_lines, final_font, current_font_size

        # Elimina comillas si las hay para no duplicarlas y los espacios extra
        clean_text_overlay = text_overlay.replace('"', '').strip()

        # Ajusta el patrón de reemplazo para que el punto y espacio se convierta en punto y salto de línea.
        # Esto es si quieres forzar un salto de línea después de cada oración.
        formatted_text = clean_text_overlay.replace('. ', '.\n').replace('? ', '?\n').replace('! ', '!\n')
        print(f"DEBUG IMAGEN: Texto formateado para superposición: '{formatted_text}'")

        # Obtener las líneas envueltas y el tamaño de la fuente
        lines, final_font_obj, final_font_size = get_wrapped_text_and_font_size(
            formatted_text, max_text_width_pixels, 90, 30, draw, font_path_to_use, insta_height
        )
        print(f"DEBUG IMAGEN: Texto envuelto en {len(lines)} líneas con tamaño de fuente: {final_font_size}")

        # Calcular la altura total del texto para centrarlo verticalmente de forma precisa
        # Sumar las alturas de cada línea usando textbbox para mayor precisión
        total_text_height = sum([(draw.textbbox((0,0), l, font=final_font_obj)[3] - draw.textbbox((0,0), l, font=final_font_obj)[1]) for l in lines])
        print(f"DEBUG IMAGEN: Altura total del texto calculada: {total_text_height}")

        y_text_start = (insta_height - total_text_height) // 2
        print(f"DEBUG IMAGEN: Posición inicial Y para el texto: {y_text_start}")

        # Color rojo para el texto
        text_color = (255, 0, 0, 255) # RGBA para rojo sólido

        # Dibujar cada línea de texto
        current_y = y_text_start
        for line_num, line in enumerate(lines):
            # Centrar horizontalmente
            bbox = draw.textbbox((0,0), line, font=final_font_obj)
            text_width = bbox[2] - bbox[0]
            x_text = (insta_width - text_width) // 2
            draw.text((x_text, current_y), line, font=final_font_obj, fill=text_color, align="center")
            print(f"DEBUG IMAGEN: Dibujando línea {line_num}: '{line}' en ({x_text}, {current_y})")
            current_y += (bbox[3] - bbox[1]) # Mover a la siguiente línea

        # Guardar la imagen procesada en un buffer de memoria
        output_buffer = io.BytesIO()
        story_canvas.save(output_buffer, format="PNG")
        output_buffer.seek(0) # Mueve el puntero al inicio del buffer

        print("DEBUG IMAGEN: Imagen procesada y guardada en memoria.")
        return output_buffer

    except Exception as e:
        print(f"ERROR IMAGEN: Fallo al procesar la imagen: {e}")
        print(f"DETALLE DEL ERROR: {str(e)}") # Imprimir el detalle del error
        # Re-lanza el error para que el handler lo capture y envíe el mensaje al usuario
        raise



# Handlers para el Bot de Telegram

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name
    print(f"DEBUG: Comando /start recibido de {user_name} ({user_id})")
    await update.message.reply_text(f'¡Hola {user_name}! Soy tu bot para crear historias motivadoras de perfumes. Envía una imagen de un perfume y generaré una frase para ella. Escribe /reset para reiniciar la conversación.')
    conversation_history[user_id] = []

async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    if user_id in conversation_history:
        del conversation_history[user_id]
    print(f"DEBUG: Comando /reset recibido de {user_id}. Historial reiniciado.")
    await update.message.reply_text('Conversación reiniciada. ¿Listo para otra historia de perfume?')

# Nuevo manejador para FOTOS
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    print(f"DEBUG: Foto recibida de {user_id}")

    await update.message.reply_text("¡Foto recibida! Dame un momento para generar una frase y procesar tu imagen...")

    try:
        # Descargar la foto (Telegram puede enviar múltiples tamaños, toma el más grande)
        file_id = update.message.photo[-1].file_id
        telegram_file = await context.bot.get_file(file_id)
        image_bytes = io.BytesIO()
        await telegram_file.download_to_memory(image_bytes)
        image_bytes.seek(0) # Mueve el puntero al inicio para que Pillow lo lea

        # 1. Llamar a la IA para obtener la frase motivadora
        # Puedes enviar un prompt simple, la clave es el BUSINESS_PROMPT
        ai_phrase = await obtener_respuesta_ia(user_id, "Genera una frase motivadora, corta y aspiracional para un perfume.")
        
        if not ai_phrase or "Lo siento" in ai_phrase: # Si la IA falló o dio un mensaje de error
            await update.message.reply_text(ai_phrase) # Envía el mensaje de error de la IA
            return

        # 2. Procesar la imagen con la frase
        processed_image_buffer = await process_image(image_bytes.getvalue(), ai_phrase)

        # 3. Enviar la imagen procesada de vuelta
        await update.message.reply_photo(photo=processed_image_buffer)
        await update.message.reply_text("¡Aquí tienes tu historia de perfume con una frase para inspirarte!")

    except Exception as e:
        print(f"ERROR: Fallo en handle_photo para {user_id}: {e}")
        await update.message.reply_text("Lo siento, no pude procesar tu imagen. Asegúrate de que sea una foto válida.")

# Manejador para mensajes de texto que no son comandos (si aún quieres el chat normal)
async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user_message = update.message.text
    print(f"DEBUG: Mensaje de texto recibido de {user_id}: '{user_message}'")
    await update.message.reply_text("Para crear una historia, por favor, ¡envíame una foto de un perfume!.")


# Manejador de errores
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    print(f"ERROR: Update {update} caused error {context.error}")

# función principal para ejecutar el bot
def main() -> None:
    print("DEBUG: Iniciando el bot de Telegram...")
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("reset", reset_command))
    application.add_handler(MessageHandler(filters.PHOTO, handle_photo)) # nuevo handler para fotos
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)) # handler para texto (no comandos)

    application.add_error_handler(error_handler)

    print("DEBUG: Bot de Telegram configurado. ¡Iniciando polling!")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
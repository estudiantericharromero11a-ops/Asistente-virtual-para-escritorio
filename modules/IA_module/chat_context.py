
"""Gestión del historial de conversación y comunicación con Ollama."""

import ollama

from core.process_log import log_process
from .personality import (
    ModoPersonalidad,
    PerfilPersonalidad,
    detectar_comando_personalidad,
    modos_disponibles,
    seleccionar_personalidad,
)
from .response_policy import PoliticaRespuesta, graduar_respuesta
from .stop_control import ControlGeneracion


class ContextoChat:
    """Mantiene el contexto conversacional y solicita respuestas al modelo."""

    def __init__(self, control_generacion: ControlGeneracion | None = None):
        """Inicializa el historial con las instrucciones de sistema.

        Returns:
            None.
        """
        self.historial = [
            {
                "role": "system",
                "content": (
                    "Eres Thania, una asistente de inteligencia artificial "
                    "que responde en español. Sé transparente: no afirmes "
                    "ser una persona humana ni tener emociones reales."
                ),
            }
        ]
        self.personalidad_preferida: ModoPersonalidad | None = None
        self.personalidad = seleccionar_personalidad("hola")
        self.control_generacion = control_generacion or ControlGeneracion()

    def mensaje_inicial(self):
        """Genera y almacena el mensaje de bienvenida del asistente.

        Returns:
            Texto de bienvenida generado por Ollama.
        """
        mensaje = {
            "role": "user",
            "content": (
                "Explícale al usuario en qué puedes ayudarle y pregúntale "
                "qué quiere hacer."
            ),
        }
        self.personalidad = seleccionar_personalidad(
            mensaje["content"], self.personalidad_preferida
        )
        politica = graduar_respuesta("hola")
        self._registrar_politica(politica)
        respuesta = ollama.chat(
            model="gemma3:4b",
            messages=self._preparar_mensajes(mensaje, politica),
            options={"num_predict": politica.max_tokens},
        )
        contenido = respuesta["message"]["content"]
        self.historial.extend((mensaje, {"role": "assistant", "content": contenido}))
        return contenido

    def responder(self, texto, mostrar):
        """Envía un mensaje al modelo y transmite la respuesta por fragmentos.

        Args:
            texto: Mensaje escrito por el usuario.
            mostrar: Callback invocado con cada fragmento de texto recibido.

        Returns:
            None. La respuesta se envía al callback y se añade al historial.
        """
        mensaje = {"role": "user", "content": texto}

        es_comando, modo = detectar_comando_personalidad(texto)
        if es_comando:
            contenido = self._cambiar_personalidad(modo)
            mostrar(contenido)
            self.historial.extend(
                (mensaje, {"role": "assistant", "content": contenido})
            )
            return

        self.personalidad = seleccionar_personalidad(
            texto, self.personalidad_preferida
        )
        politica = graduar_respuesta(texto)
        self._registrar_politica(politica)
        partes = []

        iterador = ollama.chat(
            model="gemma3:4b",
            messages=self._preparar_mensajes(mensaje, politica),
            stream=True,
            options={"num_predict": politica.max_tokens},
        )
        try:
            for fragmento in iterador:
                if self.control_generacion.esta_detenida():
                    break
                contenido = fragmento["message"]["content"]
                if contenido:
                    partes.append(contenido)
                    mostrar(contenido)
        finally:
            cerrar = getattr(iterador, "close", None)
            if callable(cerrar):
                cerrar()

        respuesta = "".join(partes)
        self.historial.extend(
            (mensaje, {"role": "assistant", "content": respuesta})
        )

    def registrar_accion_externa(
        self, texto: str, accion: str, consulta: str
    ) -> None:
        """Conserva en el historial una acción ejecutada por otro módulo.

        Args:
            texto: Solicitud original del usuario.
            accion: Identificador de la acción multimedia.
            consulta: Consulta que se enviará al módulo multimedia.

        Returns:
            None.
        """
        resumen = f"Envié a YouTube la consulta: {consulta}."
        self.historial.extend(
            (
                {"role": "user", "content": texto},
                {
                    "role": "assistant",
                    "content": f"Acción externa ({accion}): {resumen}",
                },
            )
        )

    def _preparar_mensajes(
        self, mensaje: dict[str, str], politica: PoliticaRespuesta
    ) -> list[dict[str, str]]:
        """Construye el prompt temporal con personalidad y longitud objetivo.

        Args:
            mensaje: Mensaje del usuario que se enviará al modelo.
            politica: Política de longitud seleccionada para este turno.

        Returns:
            Historial de conversación con instrucciones vigentes para el turno.
        """
        instrucciones_sistema = (
            f"{self.historial[0]['content']}\n\n"
            f"Estilo conversacional: {self.personalidad.instrucciones}\n"
            f"Extensión de respuesta: {politica.instrucciones}"
        )
        return [
            {"role": "system", "content": instrucciones_sistema},
            *self.historial[1:],
            mensaje,
        ]

    def _registrar_politica(self, politica: PoliticaRespuesta) -> None:
        """Imprime el estilo y los límites seleccionados sin revelar el texto.

        Args:
            politica: Política que se usará en el siguiente llamado al modelo.

        Returns:
            None.
        """
        log_process(
            "ia.response_policy",
            f"Nivel={politica.nivel.value}; personalidad={self.personalidad.modo.value}; "
            f"objetivo_caracteres={politica.max_caracteres}; "
            f"limite_tokens={politica.max_tokens}",
        )

    def _cambiar_personalidad(self, modo: ModoPersonalidad | None) -> str:
        """Actualiza el estilo o devuelve ayuda para el comando de personalidad.

        Args:
            modo: Estilo solicitado; ``None`` indica un comando inválido o sin
                argumento.

        Returns:
            Confirmación del cambio o lista de estilos disponibles.
        """
        if modo is None:
            return (
                "Usa /persona seguido de uno de estos estilos: "
                f"{modos_disponibles()}. Usa /persona auto para cambiar "
                "el estilo automáticamente según cada mensaje."
            )

        if modo is ModoPersonalidad.AUTO:
            self.personalidad_preferida = None
            self.personalidad = seleccionar_personalidad("hola")
            return (
                "Personalidad automática activada; ajustaré el tono "
                "según cada mensaje."
            )

        self.personalidad_preferida = modo
        self.personalidad = PerfilPersonalidad(modo)
        return f"Personalidad conversacional cambiada a: {modo.value}."
/*
 * Un color por barra, con los colores del dashboard. El amarillo va más
 * oscuro (#F2A600 en vez de #FFBE0B) porque el claro no se distingue del
 * fondo blanco. Este orden pasó el validador de paletas (vecinos
 * distinguibles también para daltónicos); el par azul–morado de la vuelta
 * queda justo, por eso cada barra lleva borde negro y su nombre abajo.
 */
export const PALETA = ["#3A86FF", "#FB5607", "#06D6A0", "#F2A600", "#FF006E", "#8338EC"];

export const colorDe = (indice) => PALETA[indice % PALETA.length];

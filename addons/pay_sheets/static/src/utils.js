/** 510 minutes become 8:30. */
export function asClock(minutes) {
    const whole = Math.round(minutes);
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

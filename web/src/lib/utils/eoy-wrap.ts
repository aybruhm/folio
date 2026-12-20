export function isYearInReviewSeason(date: Date = new Date()): boolean {
    return date.getMonth() === 11 && date.getDate() >= 15;
}

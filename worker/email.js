// One rule for "is this an email address we can write back to", shared by the report form's optional reply
// field and, later, the email-list sign-up.  Deliberately plain: one @, something on each side, a dot in the
// part after it, no spaces or angle brackets or quotes, at most 254 characters (the longest address mail
// systems accept).  It does not try to prove the address exists; only a reply or a confirmation email does.
export const EMAIL_MAX = 254;
const SHAPE = /^[^\s@<>"]+@[^\s@<>".]+(\.[^\s@<>".]+)+$/;

export function isEmail(s) {
  return typeof s === "string" && s.length <= EMAIL_MAX && SHAPE.test(s);
}

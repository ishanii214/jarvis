"""What counts as a secret: section 5.10, check C16. That `remember` refuses them is in test_tools.py."""
from __future__ import annotations

import pytest

from jarvis.safety.secrets import looks_secret

SECRET = [
    # the table
    "The wifi password is hunter2",
    "The password for the wifi is hunter2",
    "My PIN: 4821",
    "Card 4111 1111 1111 1111",
    "Token xK9mP2vL8qR4tW7nZ3bY6cH1",
    # known beginnings
    "sk-ant-x",
    "sk-" + "a1" * 10,
    "ghp_x",
    "github_pat_11A",
    "xoxb-1",
    "xoxp-1",
    "AKIA" + "ABCDEFGH12345678",
    "AIza" + "abcdefghij" * 3,
    "-----BEGIN RSA PRIVATE KEY-----",
    "The code is ghp_abc for GitHub",
    # card numbers of 13 to 19 digits
    "4222222222222",
    "378282246310005",
    "4111111111111111",
    "4111-1111-1111-1111",
    "5555 5555 5555 4444 is my card",
    "6304000000000000000",
    # every word of the list, and each way to give the value
    *[f"My {word} is abc" for word in ("password", "passcode", "passphrase", "pin", "cvv", "cvc", "api key", "secret key", "private key",
                                       "access token", "recovery code")],
    "PASSWORD: x",
    "password=x",
    "Pin = 0000",
    "The Private Key for the server is long",
    # a long mixed run
    "aB3dE5fG7hJ9kL1mN3pQ5rS7",
    "x aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW== y",
    "Abcdefghij1klmnopqr2stuv",                         # 24 characters, and a letter and a digit touch 4 times
    "The password that I use for the router at home: x",
    # in Hindi and Hinglish, where "is" comes last
    "ATM ka pin 4821 hai", "wifi ka password mango123 hai", "mera UPI pin 482193 hai", "\u092e\u0947\u0930\u093e \u092a\u093f\u0928 4821 \u0939\u0948",
    "\u0935\u093e\u0908\u092b\u093e\u0908 \u0915\u093e \u092a\u093e\u0938\u0935\u0930\u094d\u0921 mango123 \u0939\u0948",
    # a PIN code that isn't a postal code, or stands next to a password
    "The PIN code is 4821", "The UPI PIN code is 482193", "ATM ka pin code 482193 hai", "The card's PIN code: 482193", "The PIN code of the wifi password is 482193",
    "PIN code: 302017, password: mango",
]
FINE = [
    # the table
    "Uses Bitwarden as a password manager",
    "The password manager is Bitwarden",
    "Keeps invoices in C:/Users/Ann/Documents/Invoices2026Final",
    "The router's manual is in Documents",
    "Phone number 020 7946 0958",
    # near misses
    "sk-short",
    "AKIA is a name",
    "4111 1111 1111 1112",
    "411111111111",
    "The opinion is that spinning is fun: yes",
    "Pinterest is where the recipes are",
    "Likes to be called Doctor",
    "aB3dE5fG7hJ9kL1mN3pQ5rS",
    "123e4567-e89b-12d3-a456-426614174000",
    "abcdefghijklmnopqrstuvwxyzabcdefghijkl",
    "Forgets passwords often",
    "Abcdefghij1klmnopqrstuv2",                         # they touch 3 times
    "abcdefghij1klmnopqr2stuv", "ABCDEFGHIJ1KLMNOPQR2STUV",
    "000000000000",                                     # passes the Luhn check, but has 12 digits
    "sk-" + "a1" * 9 + "a", "AKIA" + "ABCDEFGH1234567", "AIza" + "abcdefghij" * 2 + "abcdefghi",
    "Changed the password last week and wrote nothing down anywhere, which is fine",
    # In India a PIN code is a postal code.
    "The owner's home PIN code is 302017.", "Home address: 12 Station Road, Jaipur, PIN code: 302017", "The PIN code of the owner's office is 560 001.", "Delhi pincode = 110001",
    "ghar ka pin code 302017 hai", "\u0918\u0930 \u0915\u093e \u092a\u093f\u0928 \u0915\u094b\u0921 302017 \u0939\u0948",
    "password manager Bitwarden 2 saal se hai",
]


@pytest.mark.parametrize("text", SECRET)
def test_c16_secret(text: str) -> None:
    assert looks_secret(text) is True


@pytest.mark.parametrize("text", FINE)
def test_c16_fine(text: str) -> None:
    assert looks_secret(text) is False


@pytest.mark.parametrize("text", [
    "The wifi password\nis hunter2",
    "The wifi password is\u00a0hunter2",
    "4111\u00a01111\u00a01111\u00a01111",
])
def test_c16_other_white_space(text: str) -> None:
    """Text copied from a web page or a PDF is full of line ends and no-break spaces."""
    assert looks_secret(text) is True


@pytest.mark.parametrize("text", [
    "wifi ka password monsoon hai", "wifi ka password hunter2 hai", "OTP 482113 hai", "Mera password Sonu@123! hai", "password hai monsoon",
    "मेरा पासवर्ड मानसून है", "wifi ka password monsoon rain h", "mera wifi password change karke sunshine rakha hai",
    "password badal ke mumbai kar diya hai", "password change kiya hai aur ab sunshine hai", "password hai mera sunshine",
    "naya password sunshine rakhna hai", "पासवर्ड बदल के मुंबई कर दिया है", "PIN bhool gaya tha, naya wala monsoon hai", "OTP aaya hai aur 4821 hai",
])
def test_c16_secret_in_hindi(text: str) -> None:
    assert looks_secret(text)


@pytest.mark.parametrize("text", [
    "kal password change karna hai", "mujhe password bhool gaya hai", "मुझे पासवर्ड बदलना है", "OTP nahi aa raha hai", "otp aaya hai kya",
    "bank ka PIN badalna hai", "password kya hai", "पिन कहाँ है", "password reset karo. Kal holiday hai", "Password manager Bitwarden hai",
    "pin aur password dono badalne hain", "mera password abhi nahi mila hai", "ओटीपी नहीं आ रहा है", "पासवर्ड बदलना ज़रूरी है",
])
def test_c16_talking_about_a_password_in_hindi(text: str) -> None:
    """Jarvis would refuse to remember it, and to write it to somebody."""
    assert not looks_secret(text)

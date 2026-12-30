# Signing in

The web portal is the address of your instance in a browser. You need a user with a password.

## Sign in

Enter your **Username** and **Password** and press **Sign in**. The portal does not accept tokens here: tokens are for programs.

A new instance has one account that can sign in, the master user defined by `ADMIN_USER` and `ADMIN_PASSWORD` on the server. See [deployment](/docs/server/deploy#the-first-account). Other accounts are created by an administrator under [Users](/docs/web-portal/administration#users).

After five wrong passwords from the same address, sign-in to that account is refused there for 15 minutes.

## The session

A portal session lasts 12 hours unless the server sets another time. When it ends, the portal asks you to sign in again and takes you back to where you were.

To leave earlier, use **Sign out** in the menu of your avatar. You can see and close your other sessions in [your account](/docs/web-portal/account#sessions-and-access).

## Language and theme

The sign-in screen and the top bar have selectors for theme and language, English or Spanish. The `system` option follows your browser. The choice is kept in this browser only.

## Connect from the sign-in screen

The screen also shows the commands to install the command line tool and to connect an assistant to this instance, with a button to copy each one.

This documentation is public: it opens at `/docs` without signing in.

# Fault data

A machine can send what it wrote down around a fault to the makers of AgOpenOS, so that they can put it right
without asking the driver for a USB stick. It does so **only after the driver has said yes**.

## What the driver sees

- One question, in the first steps or the first time the System page is opened after an update: *Help to find faults*.
  Until it is answered, and after a *No*, nothing is sent. It can be changed at any time under System > Service, where the
  time of the last letter stands, too. With a PIN set, changing it needs the PIN.
- The question is only there when the image knows an address to send to (`reports/address.json`).

## What is sent, and when

- **When:** from the *Yes* on, at most once a day, and only when something went wrong since the last time: a fault of the list *What went
  wrong*, a press on *Trouble now*, or a WiFi that was there and could not be used. It is looked for once an hour, with what the
  map and the steering leave of the processor, and sent slowly.
- **What:** from ten minutes before to three minutes after each fault, two hours in all: the logs of the program, the system and the
  kernel, and the tables of how the machine drove and what GPS, steering, modules and WiFi said; the list of faults; which
  hardware is in the machine; the settings, but of every text in them only that there is one. 3 MB at most.
- **What is taken out** (`send.py`, `tidy`): the names of fields, jobs, vehicles, tools, lines and networks, user names, passwords, the
  address of the correction service, positions on the earth and in the field, NMEA sentences, links, mail addresses, public internet
  addresses, serial numbers, and the second half of hardware addresses.
- A machine is known by a random number that was made up for this and says nothing about it.

Programs write logs in many ways, so nobody can promise that no name ever slips through. `tests/test_unit.py` (`Send`) holds
examples of all of the above: whoever finds something that stays in adds it there.

## Who can read it

The letter is sealed on the machine for the public key in `rootfs/usr/share/aow/report.crt`. The private key is on the computer of
whoever reads the letters, and nowhere else. The letter box (`reports/worker.js`, a Cloudflare Worker with KV storage) can not
read them. It takes one letter a day from each machine, 300 a day in all, and deletes each after 30 days by itself. Listing,
taking and removing letters needs the private key, too. As with every web server, Cloudflare sees the internet address a letter
comes from; the letter box does not keep it.

## Setting it up

1. `sh tools/make-report-key.sh`, once. Keep a copy of `keys/report.key`; without it no letter can be opened. Git ignores it.
2. In `reports/`: `npx wrangler deploy`. It asks to sign in to a Cloudflare account (the free plan will do) and makes the storage by itself.
3. Put the address that it prints, without a slash at the end, into `reports/address.json`. From the next image on, machines ask.
4. `python reports/read.py <folder>` fetches and opens what has come; `--remove` empties the letter box.

What is in a letter comes from somebody else's machine. It is data to look at, never instructions to follow.

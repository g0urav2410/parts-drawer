# The same inventory on all your computers

Parts Drawer can keep your inventory in step between computers through a cloud folder, such as Google Drive, OneDrive or Dropbox. It also gives you a backup away from your computer. You need no new account: the cloud app you already have does the carrying.

## Set it up

1. Install your cloud app on each computer and sign in with the same account. For Google Drive that is [Google Drive for desktop](https://www.google.com/drive/download/).
2. On the computer that has your inventory, open **Settings**, find **Same inventory on all your computers**, and press **Use Google Drive** (or the one you have).
3. On the other computer, install Parts Drawer. On its first screen, choose **Get that inventory** and pick the same cloud folder.

That is all. Changes are sent a few seconds after you make them, and when you close the program. How fast they reach the other computer depends on your cloud app. "In sync" at the bottom left means that this computer has handed everything to your cloud app.

Any other program that keeps a folder in step works too, such as Nextcloud or Syncthing. Choose **Another folder**, or type it.

## Use one computer at a time

Give the cloud app a moment to upload before you shut one computer down and go to the other.

If both computers were changed before they could be brought together, Parts Drawer asks which inventory to keep. It shows the number of parts and the last changes of each. It does not mix the two. The one you do not keep is saved in the `backups` folder of your inventory, with a name that starts with `not-chosen`.

Without internet, everything goes on working. The changes go out once the cloud folder is back.

## What is in the cloud folder

A folder called `Parts Drawer sync`:

| Folder | What it holds |
|---|---|
| `copies` | the newest inventory of each computer |
| `files` | your datasheets and photos |
| `backups` | one older copy for each day, the last 30 from each computer |

Your parts, places, parts lists, prices and history go there. The address of a light controller does too. The phone key and your KiCad folders stay on each computer. The files are not encrypted beyond what your cloud service does, so do not share that folder with people who should not see your inventory.

## Go back to an older day

1. Close Parts Drawer on all your computers.
2. In Settings, "Your data" shows the folder of your inventory. Rename the `parts.db` in it to keep it.
3. Copy a file from `backups` in the cloud folder into it, and name it `parts.db`.
4. Start Parts Drawer. Your other computers then get that inventory.

## Please do not

- **Do not put your inventory folder itself into the cloud folder.** A cloud app can copy the database while it is being written, and that can damage it. Settings warns you if it is in one.
- Do not rename or move files inside `Parts Drawer sync`.

## If something is wrong

| You see | Do this |
|---|---|
| The folder cannot be reached | Start your cloud app and sign in. Parts Drawer goes on by itself |
| The other computer has a newer Parts Drawer | Update this one |
| Changes do not arrive | Look at your cloud app on both computers: is it signed in, online, and not full? |

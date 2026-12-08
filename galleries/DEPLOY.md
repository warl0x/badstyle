# Private gallery delivery

Route the entire HTTPS path `/galleries/` on the photography website to this WSGI service, preserving the path. Serve the rest of the portfolio as before. Configure the proxy to permit 64 MiB uploads and long responses during ZIP creation. Use one persistent private disk shared by the service workers. The public website directory and Git must never contain that disk's contents.

Install the packages from requirements.txt in an isolated Python 3.11+ environment. Set GALLERY_DATA to an absolute directory on the private disk and GALLERY_ADMIN_KEY to a randomly generated studio credential (at least 32 characters) through the host's secret settings. Run from this directory:

    gunicorn --bind 0.0.0.0:8000 --workers 2 --threads 2 --timeout 300 service:application

Open /galleries/studio over HTTPS, enter the studio key, select the photos and copy the returned link. The link is a bearer credential. Only share it with the intended recipient. There is no public directory of shoots. The key in the URL fragment is exchanged for a secure gallery-scoped cookie. Originals are stored on private disk and retain their file metadata. Disable logging of request bodies, cookies and authorization headers. Provision enough space for originals and the generated ZIP, plus thumbnails and temporary files. Back up the private volume under the studio's normal client-retention policy.

Before routing production traffic, verify a small test shoot with two sample images in a separate client browser. Check the thumbnail grid, each original and the ZIP. Opening a file URL in a fresh browser without the client link should return 404.

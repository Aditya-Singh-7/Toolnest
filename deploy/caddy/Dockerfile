# The official Caddy, built again with a newer Go: the official image has Go 1.27.3, which has 7 known issues.
# The builder image has Go 1.27.5. Same version, no added modules. Go checks the downloaded modules against its
# public checksum database, sum.golang.org. When an official image has the fixed Go, use that one and delete this file.
FROM caddy:2.11.9-builder-alpine@sha256:9b3b78b3c3217d80a9c3b1ed0bef225f88a08b13b6ab49d2acb9c25236ce2d8b AS build
RUN xcaddy build v2.11.9 --output /caddy

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=build /caddy /usr/bin/caddy

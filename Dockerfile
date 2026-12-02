FROM node:20-alpine
RUN npm install -g cloudgpu-mcp@0.16.10
ENTRYPOINT ["cloudgpu-mcp"]

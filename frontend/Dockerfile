# Frontend Dockerfile
FROM node:18-alpine

WORKDIR /app

# Copy package.json and package-lock.json
COPY package*.json ./

# Install dependencies
RUN npm install

# Copy source code
COPY . .

# Build for production (optional, for dev we just run dev)
# RUN npm run build

# Expose port
EXPOSE 5173

# Start app
CMD ["npm", "run", "dev", "--", "--host"]

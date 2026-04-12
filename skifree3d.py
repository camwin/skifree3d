import pygame
import random
import math
import socket
import json
import time
import uuid

# --- Constants ---
MY_ID = str(uuid.uuid4())
MULTIPLAYER_PORT = 54321
MULTIPLAYER_ENABLED = False

WIDTH, HEIGHT = 1280, 720
FPS = 60
PLAYER_SPEED = 3
TURN_SPEED = 4 # Slightly more responsive turning
MAX_SPEED = 10 # Reduced max speed further
GRAVITY = 0.5 # For jumping

# New Physics Constants
FALL_LINE_ACCEL = 0.06      # More acceleration to feel less "stuck"
CARVING_FRICTION = 0.001    # Drastically reduced to prevent getting stuck when turning
BASE_FRICTION = 0.001       # Reduced base friction
# Colors
WHITE = (255, 255, 255)
BLUE = (135, 206, 235) # Sky
GREEN = (34, 139, 34) # Tree color
BROWN = (139, 69, 19) # Tree trunk
GRAY = (128, 128, 128) # Rock color
RED = (255, 0, 0)
BLACK = (0, 0, 0)

# --- Game Setup ---
screen = None
font = None
clock = None

def get_ground_y(z):
    """Calculates the ground height (undulation) at a given z-distance."""
    # Combine several sine waves for a more natural terrain
    y = math.sin(z * 0.01) * 30  # Gentle long rolls
    y += math.sin(z * 0.05) * 10 # Medium bumps
    y += math.sin(z * 0.025) * 5   # Small details
    return y

class Player:
    def __init__(self):
        self.x = WIDTH // 2
        self.z = 0 # distance down the slope
        self.y = 50 # height off the ground
        self.speed = PLAYER_SPEED
        self.angle = 0
        self.is_jumping = False
        self.y_velocity = 0
        self.crashed = False
        self.crash_timer = 0
        self.eaten = False
        self.particles = []

    def update(self, keys):
        if self.crashed:
            self.crash_timer -= 1
            if self.crash_timer <= 0:
                self.crashed = False
                self.speed = PLAYER_SPEED
            else:
                self.speed *= 0.95 # slow down
                if self.speed < 0.1: self.speed = 0
                self.z += self.speed
                return

        # --- Slope Physics ---
        # Calculate slope at player's position to affect speed
        y_ahead = get_ground_y(self.z + 1)
        y_behind = get_ground_y(self.z - 1)
        slope_effect = (y_behind - y_ahead) / 2.0

        # Turning
        if keys[pygame.K_LEFT]:
            self.angle -= TURN_SPEED
        if keys[pygame.K_RIGHT]:
            self.angle += TURN_SPEED
            
        # Mouse Turning
        mx, my = pygame.mouse.get_pos()
        center_x = WIDTH // 2
        deadzone = 50
        if mx < center_x - deadzone:
            self.angle -= min(TURN_SPEED, (center_x - deadzone - mx) * 0.05)
        elif mx > center_x + deadzone:
            self.angle += min(TURN_SPEED, (mx - (center_x + deadzone)) * 0.05)

        # --- New Speed and Movement Physics ---
        angle_rad = math.radians(self.angle)
        cos_angle = math.cos(angle_rad)
        sin_angle = math.sin(angle_rad)

        # Acceleration is max when pointing down the fall line (angle 0 or 180)
        # and zero when perpendicular. `abs(cos_angle)` allows for riding switch.
        forward_accel = FALL_LINE_ACCEL * abs(cos_angle)

        # Friction is max when carving sideways (angle 90 or 270).
        # Using sin^2 makes the effect more pronounced at sharp angles.
        carving_drag = CARVING_FRICTION * (sin_angle ** 2)

        # Update speed based on new physics
        self.speed += forward_accel
        self.speed += slope_effect * 0.2 # Slopes have a stronger effect
        self.speed -= (BASE_FRICTION + carving_drag)

        # Down arrow is an extra brake
        if keys[pygame.K_DOWN]:
            self.speed *= 0.90 # Apply a strong multiplicative brake

        # Clamp speed
        if self.speed > MAX_SPEED:
            self.speed = MAX_SPEED
        if self.speed < 0.5 and not self.crashed: # Prevent getting stuck
            self.speed = 0.5
        if self.speed < 0:
            self.speed = 0

        # Decompose velocity into components based on angle
        if not hasattr(self, 'dz'):
            self.dz = 0
            
        if not self.is_jumping:
            self.dz = self.speed * abs(cos_angle)
            
        self.z += self.dz # Distance down the mountain
        
        # When riding switch (cos_angle < 0), the tail leads, reversing horizontal carve direction
        direction_multiplier = 1 if cos_angle >= 0 else -1
        # Boost horizontal speed specifically when pointed more sideways
        sideways_boost = 1.5 + (abs(sin_angle) * 2.0)
        target_dx = self.speed * sin_angle * direction_multiplier * sideways_boost
        
        # Apply momentum to horizontal movement for smoother transitions
        if not hasattr(self, 'dx'):
            self.dx = 0
            
        carve_intensity = abs(target_dx - self.dx)
        if carve_intensity > 2.0 and not self.is_jumping:
            num_particles = min(20, int(carve_intensity * 1.5))
            for _ in range(num_particles):
                px = self.x + random.uniform(-15, 15)
                py = 50
                pz = self.z
                # Particles spray in the direction of the current momentum
                pdx = self.dx + random.uniform(-2, 2)
                pdy = random.uniform(2, 6)
                pdz = self.dz + random.uniform(-1, 2)
                life = random.randint(15, 40)
                self.particles.append([px, py, pz, pdx, pdy, pdz, life])
                
        # Update particles
        for p in self.particles:
            p[0] += p[3]
            p[1] += p[4]
            p[2] += p[5]
            p[4] -= GRAVITY
            if p[1] < 50:
                p[1] = 50
                p[4] = 0
            p[6] -= 1
        self.particles = [p for p in self.particles if p[6] > 0]

        if not self.is_jumping:
            carve_factor = 0.06 + 0.015 * self.speed
            if carve_factor > 0.3: carve_factor = 0.3
            self.dx += (target_dx - self.dx) * carve_factor
        else:
            self.dx += (target_dx - self.dx) * 0.01 # Greatly reduced air control
        self.x += self.dx # Distance across the mountain

        # Jumping
        mouse_pressed = pygame.mouse.get_pressed()
        if (keys[pygame.K_SPACE] or mouse_pressed[0]) and not self.is_jumping:
            self.is_jumping = True
            self.y_velocity = 15
            
            # Add a burst of momentum to help start back up if stuck or moving slowly
            if self.speed < 5:
                self.speed += 3

        if self.is_jumping:
            self.y += self.y_velocity
            self.y_velocity -= GRAVITY
            if self.y <= 50:
                self.y = 50
                self.is_jumping = False
                self.y_velocity = 0

        # Player world coordinates are unbounded
        pass

    def crash(self):
        if not self.crashed:
            # This is a non-fatal crash. You slow down and recover.
            self.crashed = True
            self.crash_timer = FPS * 2 # 2 seconds
            self.speed *= 0.2

    def get_eaten(self):
        self.eaten = True
        self.speed = 0

    def draw(self):
        if self.eaten:
            return # Player is gone!

        # --- Particle Drawing ---
        for p in self.particles:
            px, py, pz, _, _, _, life = p
            z_diff = pz - self.z
            CAMERA_DISTANCE = 40
            if z_diff < -CAMERA_DISTANCE: continue
            
            scale = CAMERA_DISTANCE / (CAMERA_DISTANCE + z_diff)
            
            player_ground_y = get_ground_y(self.z)
            p_ground_y = get_ground_y(pz)
            y_diff = p_ground_y - player_ground_y
            
            player_base_y = int(HEIGHT * 0.8)
            horizon_y = int(HEIGHT / 2)
            
            # Use self.x as the screen anchor for the particles so they spray from the snowboard
            screen_x = WIDTH / 2 + (px - self.x) * scale
            height_off_ground = py - 50
            screen_y = horizon_y + (player_base_y - horizon_y) * scale - (y_diff * scale) - (height_off_ground * scale)
            
            c = min(255, max(200, 200 + life * 2))
            pygame.draw.circle(screen, (c, c, c), (int(screen_x), int(screen_y)), max(1, int(3 * scale)))

        # --- Player Drawing ---
        body_color = (0, 100, 200)  # Blue jacket
        head_color = (255, 220, 180)  # Skin tone for helmet
        snowboard_color = (200, 50, 50)  # Red snowboard

        player_base_y = int(HEIGHT * 0.8)
        body_y = player_base_y - (self.y - 50) # self.y is height off ground, 50 is base
        # Torso and Head
        pygame.draw.rect(screen, body_color, (WIDTH / 2 - 8, body_y - 25, 16, 30))
        pygame.draw.circle(screen, head_color, (WIDTH / 2, body_y - 35), 8)

        # Snowboard
        board_length = 35
        board_width = 10
        angle_rad = math.radians(self.angle)

        center_x, center_y = WIDTH / 2, body_y + 5 # At the feet

        corners = [
            (-board_width / 2, -board_length / 2),
            (board_width / 2, -board_length / 2),
            (board_width / 2, board_length / 2),
            (-board_width / 2, board_length / 2)
        ]

        rotated_corners = [(x * math.cos(angle_rad) - y * math.sin(angle_rad) + center_x,
                            x * math.sin(angle_rad) + y * math.cos(angle_rad) + center_y) for x, y in corners]

        pygame.draw.polygon(screen, snowboard_color, rotated_corners)

        if self.crashed:
            body_y = player_base_y - (self.y - 50)
            crash_text = font.render("CRASH!", True, RED)
            screen.blit(crash_text, (WIDTH / 2 - 40, body_y - 60))


class Obstacle:
    def __init__(self, x, z, type):
        self.x = x
        self.z = z
        self.type = type # "tree", "rock", "jump", "skier", "snowboarder", "snowmobile", "lift_pole"
        self.size = random.uniform(0.8, 1.5)
        self.passed = False
        self.dx = 0
        self.color = (random.randint(50, 200), random.randint(50, 200), random.randint(50, 200)) # For skiers/snowboarders

        if self.type in ["skier", "snowboarder"]:
            self.dx = random.uniform(-2.0, 2.0) # Increased speed
        elif self.type == "snowmobile":
            self.dx = random.uniform(-4, 4) # Increased speed
            if abs(self.dx) < 2: self.dx = 2 * (1 if self.dx > 0 else -1) # Ensure they are fast
            self.color = (200, 0, 0)

    def update(self):
        if self.type in ["skier", "snowboarder", "snowmobile"]:
            self.x += self.dx
            # Keep them on the 'mountain'
            # No bounds checking, let them ski endlessly
            pass

    def draw(self, player_z, player_x, player_ground_y):
        # Perspective projection
        z_diff = self.z - player_z

        # --- New Perspective Projection ---
        CAMERA_DISTANCE = 40
        if z_diff < -CAMERA_DISTANCE: return None # Behind camera

        # Scale based on distance from camera, not just player
        scale = CAMERA_DISTANCE / (CAMERA_DISTANCE + z_diff)
        
        # --- Ground Undulation ---
        obj_ground_y = get_ground_y(self.z)
        y_diff = obj_ground_y - player_ground_y

        player_base_y = int(HEIGHT * 0.8)
        horizon_y = int(HEIGHT / 2)

        screen_x = WIDTH / 2 + (self.x - player_x) * scale
        screen_y = horizon_y + (player_base_y - horizon_y) * scale - (y_diff * scale)

        if not (0 < screen_x < WIDTH and -200 < screen_y < HEIGHT + 200):
            return None

        if self.type == "tree":
            trunk_w = 14 * scale * self.size
            trunk_h = 25 * scale * self.size
            
            # Dark, dead wood trunk
            trunk_rect = pygame.Rect(screen_x - trunk_w / 2, screen_y - trunk_h, trunk_w, trunk_h)
            pygame.draw.rect(screen, (50, 30, 20), trunk_rect)
            
            # Jagged, menacing pine layers
            base_y = screen_y - trunk_h * 0.6
            layer_w = 60 * scale * self.size
            layer_h = 50 * scale * self.size
            
            # 3 overlapping sharp triangles with dark outlines
            colors = [(10, 35, 15), (15, 45, 20), (20, 55, 25)] # Very dark greens
            
            for i, color in enumerate(colors):
                w = layer_w * (1.0 - i * 0.25)
                h = layer_h * (1.0 - i * 0.1)
                y_offset = i * layer_h * 0.4
                
                points = [
                    (screen_x - w/2, base_y - y_offset),
                    (screen_x + w/2, base_y - y_offset),
                    (screen_x, base_y - y_offset - h)
                ]
                # Fill
                pygame.draw.polygon(screen, color, points)
                # Menacing black/dark outline
                pygame.draw.polygon(screen, (0, 15, 0), points, max(1, int(2 * scale)))
            
            # Collision rect based roughly on trunk and lower branches
            coll_w = trunk_w * 2.0
            coll_h = trunk_h + layer_h * 1.5
            return pygame.Rect(screen_x - coll_w/2, screen_y - coll_h, coll_w, coll_h)

        elif self.type == "rock":
            rock_r = 25 * scale * self.size
            pygame.draw.circle(screen, GRAY, (screen_x, screen_y), rock_r)
            return pygame.Rect(screen_x - rock_r, screen_y - rock_r, rock_r*2, rock_r*2)
        
        elif self.type == "jump":
            jump_w = 80 * scale * self.size
            jump_h = 20 * scale * self.size
            points = [
                (screen_x - jump_w/2, screen_y),
                (screen_x + jump_w/2, screen_y),
                (screen_x + jump_w/2, screen_y - jump_h),
                (screen_x - jump_w/2, screen_y - jump_h*0.8),
            ]
            pygame.draw.polygon(screen, WHITE, points)
            pygame.draw.lines(screen, GRAY, True, points, max(1, int(2*scale)))
            return pygame.Rect(screen_x - jump_w/2, screen_y - jump_h, jump_w, jump_h)
        
        elif self.type == "skier":
            body_h = 35 * scale * self.size
            body_w = 12 * scale * self.size
            
            body_rect = pygame.Rect(screen_x - body_w/2, screen_y - body_h, body_w, body_h)
            pygame.draw.rect(screen, self.color, body_rect)
            pygame.draw.circle(screen, (255, 220, 180), (screen_x, screen_y - body_h - (5*scale)), 5*scale) # Head
            
            # Skis
            ski_l = 30 * scale * self.size
            ski_w = 3 * scale * self.size
            pygame.draw.rect(screen, BLACK, (screen_x - body_w*0.6, screen_y - ski_l, ski_w, ski_l))
            pygame.draw.rect(screen, BLACK, (screen_x + body_w*0.3, screen_y - ski_l, ski_w, ski_l))

            return pygame.Rect(screen_x - body_w, screen_y - body_h, body_w*2, body_h)

        elif self.type == "snowboarder":
            body_h = 35 * scale * self.size
            body_w = 12 * scale * self.size
            
            body_rect = pygame.Rect(screen_x - body_w/2, screen_y - body_h, body_w, body_h)
            pygame.draw.rect(screen, self.color, body_rect)
            pygame.draw.circle(screen, (255, 220, 180), (screen_x, screen_y - body_h - (5*scale)), 5*scale) # Head

            # Snowboard
            board_l = 30 * scale * self.size
            board_w = 8 * scale * self.size
            angle_rad = math.radians(30) # Fixed angle for simplicity
            center_x, center_y = screen_x, screen_y - board_l/4
            corners = [(-board_w / 2, -board_l / 2), (board_w / 2, -board_l / 2), (board_w / 2, board_l / 2), (-board_w / 2, board_l / 2)]
            rotated_corners = [(x * math.cos(angle_rad) - y * math.sin(angle_rad) + center_x,
                                x * math.sin(angle_rad) + y * math.cos(angle_rad) + center_y) for x, y in corners]
            pygame.draw.polygon(screen, BLACK, rotated_corners)

            return pygame.Rect(screen_x - board_w, screen_y - body_h, board_w*2, body_h)

        elif self.type == "snowmobile":
            body_w = 40 * scale * self.size
            body_h = 20 * scale * self.size
            track_h = 10 * scale * self.size
            
            pygame.draw.rect(screen, self.color, (screen_x - body_w/2, screen_y - body_h, body_w, body_h))
            pygame.draw.rect(screen, BLACK, (screen_x - body_w/2, screen_y, body_w * 0.9, track_h))
            pygame.draw.rect(screen, BLACK, (screen_x + body_w*0.2, screen_y, 20*scale, 5*scale)) # Front ski
            return pygame.Rect(screen_x - body_w/2, screen_y - body_h, body_w, body_h + track_h)

        elif self.type == "lift_pole":
            pole_w = 8 * scale * self.size
            pole_h = 150 * scale * self.size
            cross_w = 40 * scale * self.size
            pygame.draw.rect(screen, GRAY, (screen_x - pole_w/2, screen_y - pole_h, pole_w, pole_h))
            pygame.draw.rect(screen, GRAY, (screen_x - cross_w/2, screen_y - pole_h, cross_w, pole_w))
            return pygame.Rect(screen_x - pole_w/2, screen_y - pole_h, pole_w, pole_h)

        return None

class Yeti:
    def __init__(self):
        self.z = -500
        self.x = WIDTH // 2
        self.speed = MAX_SPEED + 0.6 # Make Yeti slightly faster so it can pass the player
        self.active = False
        self.spawn_distance = 3000 # Give player more time before the chase
        self.target = None
        self.hunt_timer = 0
        self.eating_timer = 0

    def update(self, player, obstacles):
        if not self.active and player.z > self.spawn_distance:
            self.active = True
            self.z = player.z - 1000 # Spawn further behind
            self.x = player.x
            self.target = player
            self.hunt_timer = FPS * 10 # Hunt player for 10 seconds

        if self.active:
            if self.eating_timer > 0:
                self.eating_timer -= 1
                # If player runs into the Yeti while it's eating, they crash
                if abs(self.z - player.z) < 30 and abs(self.x - player.x) < 30:
                    player.crash()
                return False # Yeti is busy eating
                
            self.hunt_timer -= 1
            if self.hunt_timer <= 0:
                # Time to find a new target
                if self.target == player:
                    # Switch to an NPC if possible
                    nearby_npcs = [o for o in obstacles if o.type in ["skier", "snowboarder"] and o.z > player.z and abs(o.z - self.z) < 1500]
                    if nearby_npcs:
                        self.target = random.choice(nearby_npcs)
                        self.hunt_timer = FPS * random.randint(5, 8) # Hunt NPC for 5-8 seconds
                    else: # No NPCs, keep hunting player
                        self.target = player
                        self.hunt_timer = FPS * 10
                else: # Was hunting an NPC, switch back to player
                    self.target = player
                    self.hunt_timer = FPS * random.randint(8, 12)

            if self.target:
                self.z += self.speed
                # Move towards target's x position
                if self.x < self.target.x:
                    self.x += 1.8 # Faster side-to-side movement
                if self.x > self.target.x:
                    self.x -= 1.8

            # Check for catch
            if self.target == player:
                if abs(self.z - player.z) < 20 and abs(self.x - player.x) < 10:
                    return True # Game over
            elif self.target: # Target is an NPC
                if abs(self.z - self.target.z) < 30 and abs(self.x - self.target.x) < 30: # Easier to catch NPC
                    # Caught an NPC. Remove it and STOP to eat.
                    if self.target in obstacles:
                        obstacles.remove(self.target)
                    self.target = player
                    self.hunt_timer = FPS * 10
                    self.eating_timer = FPS * 3.5 # Stop and eat for 3.5 seconds

        return False

    def draw(self, player_z, player_x, player_ground_y):
        if not self.active:
            return

        z_diff = self.z - player_z
        CAMERA_DISTANCE = 40
        if z_diff < -CAMERA_DISTANCE: return

        scale = CAMERA_DISTANCE / (CAMERA_DISTANCE + z_diff)
        
        obj_ground_y = get_ground_y(self.z)
        y_diff = obj_ground_y - player_ground_y

        player_base_y = int(HEIGHT * 0.8)
        horizon_y = int(HEIGHT / 2)

        screen_x = WIDTH / 2 + (self.x - player_x) * scale
        screen_y = horizon_y + (player_base_y - horizon_y) * scale - (y_diff * scale)

        if not (0 < screen_x < WIDTH and -200 < screen_y < HEIGHT + 200):
            return

        yeti_w = 60 * scale
        yeti_h = 80 * scale
        
        # --- New Yeti Colors for Visibility ---
        main_fur_color = (90, 80, 70) # Dark brownish-gray
        limb_color = (70, 60, 50) # Even darker for limbs
        belly_color = (130, 120, 110) # Lighter belly patch

        # Animated Legs and Arms (drawn first, to be behind the body)
        leg_w, leg_h = yeti_w * 0.3, yeti_h * 0.4
        arm_w, arm_h = yeti_w * 0.25, yeti_h * 0.6
        anim_offset = 0 if getattr(self, 'eating_timer', 0) > 0 else math.sin(self.z * 0.15) # Pause animation while eating
        pygame.draw.rect(screen, limb_color, (screen_x - yeti_w*0.4 + anim_offset * yeti_w * 0.1, screen_y - leg_h, leg_w, leg_h))
        pygame.draw.rect(screen, limb_color, (screen_x + yeti_w*0.1 - anim_offset * yeti_w * 0.1, screen_y - leg_h, leg_w, leg_h))
        pygame.draw.rect(screen, limb_color, (screen_x - yeti_w*0.7, screen_y - yeti_h*0.8 + anim_offset * yeti_h * 0.1, arm_w, arm_h))
        pygame.draw.rect(screen, limb_color, (screen_x + yeti_w*0.45, screen_y - yeti_h*0.8 - anim_offset * yeti_h * 0.1, arm_w, arm_h))

        # Body
        body_rect = pygame.Rect(screen_x - yeti_w/2, screen_y - yeti_h, yeti_w, yeti_h * 0.9)
        pygame.draw.rect(screen, main_fur_color, body_rect)

        # Belly Patch
        belly_w, belly_h = yeti_w * 0.6, yeti_h * 0.5
        belly_rect = pygame.Rect(screen_x - belly_w/2, screen_y - yeti_h * 0.8, belly_w, belly_h)
        pygame.draw.ellipse(screen, belly_color, belly_rect)

        # Face
        eye_size = max(1, 5 * scale)
        pygame.draw.circle(screen, RED, (screen_x - yeti_w/4, screen_y - yeti_h*0.7), eye_size) # Menacing red eyes
        pygame.draw.circle(screen, RED, (screen_x + yeti_w/4, screen_y - yeti_h*0.7), eye_size)
        pygame.draw.line(screen, BLACK, (screen_x - yeti_w*0.2, screen_y - yeti_h*0.55), (screen_x + yeti_w*0.2, screen_y - yeti_h*0.55), max(1, int(3*scale)))

def get_obstacle_type(x, z):
    # Determine if this spot is a trail or tree line
    # Positive values are trails, negative are trees
    # A mix of sine waves creates organic looking trails that wind down the mountain
    trail_val = math.sin(x / 400.0) + math.sin((x - z/2.5) / 600.0) + math.sin(x / 150.0) * 0.5
    
    if trail_val < 0.2:
        # Thick tree line
        r = random.random()
        if r < 0.95: return "tree"
        else: return "rock"
    else:
        # Open trail
        r = random.random()
        if r < 0.01: return "tree"
        elif r < 0.03: return "rock"
        elif r < 0.10: return "jump"
        elif r < 0.20: return "skier"
        elif r < 0.30: return "snowboarder"
        elif r < 0.32: return "snowmobile"
        else: return None # Empty space on trail

def draw_remote_player(p_data, player_z, player_x, player_ground_y):
    z_diff = p_data['z'] - player_z
    CAMERA_DISTANCE = 40
    if z_diff < -CAMERA_DISTANCE: return

    scale = CAMERA_DISTANCE / (CAMERA_DISTANCE + z_diff)
    obj_ground_y = get_ground_y(p_data['z'])
    y_diff = obj_ground_y - player_ground_y

    player_base_y = int(HEIGHT * 0.8)
    horizon_y = int(HEIGHT / 2)

    screen_x = WIDTH / 2 + (p_data['x'] - player_x) * scale
    height_off_ground = p_data['y'] - 50
    screen_y = horizon_y + (player_base_y - horizon_y) * scale - (y_diff * scale) - (height_off_ground * scale)

    if not (0 < screen_x < WIDTH and -200 < screen_y < HEIGHT + 200):
        return

    # Draw body
    pygame.draw.rect(screen, (0, 200, 100), (screen_x - 8*scale, screen_y - 25*scale, 16*scale, 30*scale))
    pygame.draw.circle(screen, (255, 220, 180), (screen_x, screen_y - 35*scale), max(1, int(8*scale)))

    # Draw board
    board_l = 35 * scale
    board_w = 10 * scale
    angle_rad = math.radians(p_data['angle'])
    center_x, center_y = screen_x, screen_y + 5*scale
    corners = [(-board_w / 2, -board_l / 2), (board_w / 2, -board_l / 2), (board_w / 2, board_l / 2), (-board_w / 2, board_l / 2)]
    rotated_corners = [(cx * math.cos(angle_rad) - cy * math.sin(angle_rad) + center_x,
                        cx * math.sin(angle_rad) + cy * math.cos(angle_rad) + center_y) for cx, cy in corners]
    pygame.draw.polygon(screen, (50, 200, 50), rotated_corners)
    
    # Draw Name
    name_text = font.render(p_data['id'][:4], True, BLACK)
    screen.blit(name_text, (screen_x - 20, screen_y - 60*scale))

def run_game():
    global screen, WIDTH, HEIGHT, MULTIPLAYER_ENABLED
    player = Player()
    yeti = Yeti()
    obstacles = []
    
    # Network Setup
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", MULTIPLAYER_PORT))
    sock.setblocking(False)
    remote_players = {}
    
    menu_active = False
    
    # Initial obstacles
    while len(obstacles) < 600:
        x = player.x + random.randint(-WIDTH*3.5, WIDTH*3.5)
        z = random.randint(100, 10000)
        obs_type = get_obstacle_type(x, z)
        if obs_type:
            obstacles.append(Obstacle(x, z, obs_type))

    running = True
    game_over = False
    game_over_text = ""

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False # Signal to quit
            if event.type == pygame.KEYDOWN and event.key == pygame.K_m:
                menu_active = not menu_active
            if event.type == pygame.MOUSEBUTTONDOWN and menu_active:
                mx, my = event.pos
                # Menu collision checks
                menu_w, menu_h = 300, 300
                menu_x, menu_y = WIDTH//2 - menu_w//2, HEIGHT//2 - menu_h//2
                if menu_x+50 <= mx <= menu_x+250:
                    if menu_y+50 <= my <= menu_y+90: # Resume
                        menu_active = False
                    elif menu_y+110 <= my <= menu_y+150: # Restart
                        return True
                    elif menu_y+170 <= my <= menu_y+210: # Multiplayer Toggle
                        MULTIPLAYER_ENABLED = not MULTIPLAYER_ENABLED
                    elif menu_y+230 <= my <= menu_y+270: # Quit
                        return False
            if event.type == pygame.VIDEORESIZE:
                old_width = WIDTH
                WIDTH, HEIGHT = event.w, event.h
                if WIDTH < 800: WIDTH = 800
                if HEIGHT < 600: HEIGHT = 600
                screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.RESIZABLE)
                ratio = WIDTH / old_width
                player.x *= ratio
                yeti.x *= ratio
                for obs in obstacles:
                    obs.x *= ratio
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return False # Signal to quit
                if game_over and event.key == pygame.K_r:
                    return True # Signal a restart

        keys = pygame.key.get_pressed()
        
        if not menu_active and not game_over:
            player.update(keys)
            
            if MULTIPLAYER_ENABLED:
                try:
                    data = json.dumps({'id': MY_ID, 'x': player.x, 'y': player.y, 'z': player.z, 'angle': player.angle})
                    sock.sendto(data.encode('utf-8'), ('255.255.255.255', MULTIPLAYER_PORT))
                except:
                    pass
        
        if MULTIPLAYER_ENABLED:
            while True:
                try:
                    data, addr = sock.recvfrom(1024)
                    p_data = json.loads(data.decode('utf-8'))
                    if p_data['id'] != MY_ID:
                        p_data['last_seen'] = time.time()
                        remote_players[p_data['id']] = p_data
                except:
                    break
        
        # Cleanup old remote players
        current_time = time.time()
        remote_players = {k: v for k, v in remote_players.items() if current_time - v['last_seen'] < 5}
        
        if not menu_active and not game_over:
            if yeti.update(player, obstacles) and not player.crashed:
                game_over = True
                game_over_text = "The Yeti ate you! Press 'R' to restart."
                player.get_eaten()

        # --- Drawing ---
        screen.fill(BLUE) # Sky
        pygame.draw.rect(screen, WHITE, (0, HEIGHT // 2, WIDTH, HEIGHT // 2)) # Snow

        # Sort obstacles by Z for correct drawing order
        obstacles.sort(key=lambda o: o.z, reverse=True)

        player_ground_y = get_ground_y(player.z)
        player_base_y = int(HEIGHT * 0.8)
        player_rect = pygame.Rect(WIDTH / 2 - 15, player_base_y - 40, 30, 50)

        for i, obs in enumerate(obstacles):
            obs.update() # Move dynamic obstacles

            # If obstacle is way behind or too far horizontally, respawn it
            if obs.z < player.z - 200 or abs(obs.x - player.x) > WIDTH * 4:
                if obs.type != "lift_pole":
                    spawned = False
                    while not spawned:
                        if obs.z < player.z - 200:
                            # Fell behind, spawn far ahead
                            new_z = player.z + random.randint(10000, 10500)
                            new_x = player.x + random.randint(-WIDTH*3, WIDTH*3)
                        else:
                            # Too far horizontally, spawn ahead in Z, but shifted to the side we are moving
                            new_z = player.z + random.randint(200, 10500)
                            side = 1 if getattr(player, 'dx', 0) >= 0 else -1
                            new_x = player.x + side * random.randint(int(WIDTH * 2), int(WIDTH * 3.5))
                            
                        obs_type = get_obstacle_type(new_x, new_z)
                        if obs_type:
                            obstacles[i] = Obstacle(new_x, new_z, obs_type)
                            obs = obstacles[i]
                            spawned = True

            collision_rect = obs.draw(player.z, player.x, player_ground_y)

            if not player.crashed and not obs.passed and collision_rect:
                z_diff = abs(player.z - obs.z)
                if z_diff < 5 and collision_rect.colliderect(player_rect):
                    if obs.type == "jump":
                        if not player.is_jumping:
                            player.is_jumping = True
                            player.y_velocity = 25
                    elif obs.type in ["tree", "rock", "skier", "snowboarder", "snowmobile", "lift_pole"]:
                        is_tall = obs.type in ["tree", "lift_pole"]
                        
                        # Crash if you hit a tall object, regardless of jumping
                        if is_tall:
                            player.crash()
                        # For shorter objects, crash only if not jumping
                        elif not player.is_jumping:
                            player.crash()

            if obs.z < player.z:
                obs.passed = True

        yeti.draw(player.z, player.x, player_ground_y)
        
        if MULTIPLAYER_ENABLED:
            for rp in remote_players.values():
                draw_remote_player(rp, player.z, player.x, player_ground_y)
                
        player.draw()

        # UI
        score_text = font.render(f"Distance: {int(player.z)}m", True, BLACK)
        screen.blit(score_text, (10, 10))
        
        # Menu Hint
        menu_hint = font.render("Press 'M' for Menu", True, BLACK)
        screen.blit(menu_hint, (WIDTH - 250, 10))
        
        if menu_active:
            menu_w, menu_h = 300, 300
            menu_x, menu_y = WIDTH//2 - menu_w//2, HEIGHT//2 - menu_h//2
            pygame.draw.rect(screen, (200, 200, 200), (menu_x, menu_y, menu_w, menu_h))
            pygame.draw.rect(screen, BLACK, (menu_x, menu_y, menu_w, menu_h), 4)
            
            title = font.render("MENU", True, BLACK)
            screen.blit(title, (menu_x + 110, menu_y + 10))
            
            # Buttons
            buttons = [
                ("Resume", menu_y + 50),
                ("Restart", menu_y + 110),
                (f"Multiplayer: {'ON' if MULTIPLAYER_ENABLED else 'OFF'}", menu_y + 170),
                ("Quit", menu_y + 230)
            ]
            mx, my = pygame.mouse.get_pos()
            
            for text, by in buttons:
                hover = menu_x+50 <= mx <= menu_x+250 and by <= my <= by+40
                color = (150, 150, 150) if hover else WHITE
                pygame.draw.rect(screen, color, (menu_x + 50, by, 200, 40))
                pygame.draw.rect(screen, BLACK, (menu_x + 50, by, 200, 40), 2)
                t_surf = font.render(text, True, BLACK)
                screen.blit(t_surf, (menu_x + 150 - t_surf.get_width()//2, by + 10))
                
        speed_text = font.render(f"Speed: {int(player.speed * 5)} km/h", True, BLACK)
        screen.blit(speed_text, (10, 50))

        if game_over:
            text_surf = font.render(game_over_text, True, RED)
            text_rect = text_surf.get_rect(center=(WIDTH/2, HEIGHT/2))
            pygame.draw.rect(screen, BLACK, text_rect.inflate(20, 20))
            screen.blit(text_surf, text_rect)

        pygame.display.flip()
        clock.tick(FPS)

def main():
    global screen, font, clock, WIDTH, HEIGHT
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.RESIZABLE)
    pygame.display.set_caption("SkiFree 3D")
    clock = pygame.time.Clock()
    font = pygame.font.Font(None, 36)

    while run_game():
        pass
    
    pygame.quit()

if __name__ == "__main__":
    main()
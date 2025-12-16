import random
import cv2
import numpy as np
import RPi.GPIO as GPIO
import time
from RPLCD.i2c import CharLCD
from picamera2 import Picamera2
import threading
import sys

lcd_lock = threading.Lock()

#GPIO PINS
PB_PIN = 17         # pin 11 
SERVO_PIN = 12      # pin 32 orange
IR1_PIN = 27        # pin 13 green
IR2_PIN = 22        # pin 15 purple
IR3_PIN = 26        # pin 37 blue
IN1_M1_PIN = 23     # pin 16 brown
IN2_M1_PIN = 24     # pin 18 red
ENA_M1_PIN = 18     # pin 12 blue and white
IN1_M2_PIN = 5      # pin 29 yellow
IN2_M2_PIN = 6      # pin 31 black
ENA_M2_PIN = 13     # pin 33

#OTHER VARIABLES    
color_to_number = {"pink": 1, "purple": 2, "yellow": 3}     # Mapping colors to numbers
color_ranges = {                                            # Default HSV ranges (will be adjusted live)
    "pink":   [[150, 80, 120], [179, 255, 255]],
    "purple": [[125, 80, 80], [145, 255, 255]],
    "yellow":  [[20, 100, 100], [35, 255, 255]],
}

allCups = (1, 2, 3)

ir_state = {}
ir_last_change = {}

pb_state = {}

#COMPUTER VISION
def nothing(x):
    pass

def getUserGuess(picam2, lcd):
    picam2.start()
    time.sleep(0.1)
    playersGuess = []

    print("Press the push button to take a picture...")
    
    while True:
        if GPIO.input(PB_PIN) != pb_state[0]:
            pb_state[0] = GPIO.input(PB_PIN)
            if GPIO.input(PB_PIN) == GPIO.HIGH:
                if len(order) == 3 and len(set(order)) == 3:
                    playersGuess = [color_to_number[color] for color in order]
                    print("Player Guess:", playersGuess)
                else:
                    print("Invalid detection. Must detect 3 unique cups.")
                    with lcd_lock:
                        lcd.cursor_pos = (1, 0)
                        lcd.write_string("Invalid Setup!  ")
                    continue
                break
        
        frame = picam2.capture_array()

        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        detections = []

        for color, (lower, upper) in color_ranges.items():
            mask = cv2.inRange(hsv, np.array(lower), np.array(upper))
            mask = cv2.erode(mask, None, iterations=2)
            mask = cv2.dilate(mask, None, iterations=2)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            for cnt in contours:
                if cv2.contourArea(cnt) > 1000:
                    x, y, w, h = cv2.boundingRect(cnt)
                    detections.append((x, color))
                    cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
                    cv2.putText(frame, color, (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        detections.sort(key=lambda d: d[0])
        order = [color for _, color in detections]
        cv2.putText(frame, f"Order: {' - '.join(order)}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                                
#         # Show live feed
        cv2.imshow("Live Feed", frame)
        cv2.waitKey(1)
        
        time.sleep(0.01)

    cv2.destroyAllWindows()
    picam2.stop()

    return playersGuess


#GPIO FUNCTIONS
def servomotor():
    pwm = GPIO.PWM(SERVO_PIN, 50)
    pwm.start(0)

    for angle in range(0, 181, 1):
        duty = 2 + (angle/180.0) * 10
        pwm.ChangeDutyCycle(duty)
        time.sleep(0.01)

    for angle in range(180, -1, -1):
        duty = 2 + (angle/180.0) * 10
        pwm.ChangeDutyCycle(duty)
        time.sleep(0.01)

    pwm.stop()  


def init_ir(pin):
    ir_state[pin] = GPIO.input(pin)
    ir_last_change[pin] = time.time()
    
def filtered_ir(pin, stable_time=0.03):  # 30ms stable required
    raw = GPIO.input(pin)
    now = time.time()

    if raw != ir_state[pin]:
        # Only commit change if stable long enough
        if now - ir_last_change[pin] >= stable_time:
            ir_state[pin] = raw
        ir_last_change[pin] = now

    return ir_state[pin]

def infraredDetected(IR_PIN):
    return filtered_ir(IR_PIN) == GPIO.LOW

def shuffleDCMotor(isForward, desiredCup, currentCup, remainingCups):
    cupIR1 = currentCup
    cupIR2 = currentCup
    IR1Timer = time.time()
    IR2Timer = time.time()
    IR1Detected =  True
    IR2Detected =  True
    if isForward:
        GPIO.output(IN1_M1_PIN, GPIO.LOW)
        GPIO.output(IN2_M1_PIN, GPIO.HIGH)
        while desiredCup != cupIR1 or desiredCup != cupIR2:
            if infraredDetected(IR1_PIN) != IR1Detected and time.time() - IR1Timer >= 0.15:
                IR1Detected = infraredDetected(IR1_PIN)
                IR1Timer = time.time()
                if IR1Detected:
                    while True:
                        cupIR1 = allCups[cupIR1]
                        if cupIR1 in remainingCups:
                            break
                    print(f'Cup {cupIR1} on IR1')
                    print(remainingCups)
            if infraredDetected(IR2_PIN) != IR2Detected and time.time() - IR2Timer >= 0.15:
                IR2Detected = infraredDetected(IR2_PIN)
                IR2Timer = time.time()
                if IR2Detected:
                    while True:
                        cupIR2 = allCups[cupIR2]
                        if cupIR2 in remainingCups:
                            break
                    print(f'Cup {cupIR2} on IR2')
                    print(remainingCups)
            time.sleep(0.01)

        GPIO.output(IN2_M1_PIN, GPIO.LOW)    
    else:    
        GPIO.output(IN1_M1_PIN, GPIO.HIGH)
        GPIO.output(IN2_M1_PIN, GPIO.LOW)
        while desiredCup != cupIR1 or desiredCup != cupIR2:
            if infraredDetected(IR1_PIN) != IR1Detected and time.time() - IR1Timer >= 0.15:
                IR1Detected = infraredDetected(IR1_PIN)
                IR1Timer = time.time()
                if IR1Detected:
                    while True:
                        cupIR1 = allCups[cupIR1 - 2]
                        if cupIR1 in remainingCups:
                            break
                    print(f'Cup {cupIR1} on IR1')
                    print(remainingCups)
            if infraredDetected(IR2_PIN) != IR2Detected and time.time() - IR2Timer >= 0.15:
                IR2Detected = infraredDetected(IR2_PIN)
                IR2Timer = time.time()
                if IR2Detected:
                    while True:
                        cupIR2 = allCups[cupIR2 - 2]
                        if cupIR2 in remainingCups:
                            break
                    print(f'Cup {cupIR2} on IR2')
                    print(remainingCups)
            time.sleep(0.01)

        GPIO.output(IN1_M1_PIN, GPIO.LOW)       

def displayDCMotor(isFirstCup):
    GPIO.output(IN1_M2_PIN, GPIO.LOW)
    GPIO.output(IN2_M2_PIN, GPIO.HIGH)
    if isFirstCup:
        while not infraredDetected(IR3_PIN):
            time.sleep(0.01)
    else:
        previous_ir = True
        count_ir = 0
        while(count_ir < 2):
            current_ir = infraredDetected(IR3_PIN)
            if previous_ir != current_ir:
                previous_ir = current_ir
                count_ir += 1
                time.sleep(0.005)

    GPIO.output(IN2_M2_PIN, GPIO.LOW)  


def run_timer(lcd, start_time, stop_event):
    while not stop_event.is_set():
        elapsed = int(time.time() - start_time)
        minutes = elapsed // 60
        seconds = elapsed % 60
        with lcd_lock:
            lcd.cursor_pos = (0, 0)
            lcd.write_string(f"Time: {minutes:02}:{seconds:02}  ")  # spaces to clear old digits
        time.sleep(1)


#GAME LOOP
def startGameLoop(picam2, lcd):
    with lcd_lock:
        lcd.clear()
        lcd.write_string("Game Started")
        time.sleep(2)
        lcd.clear()
        lcd.write_string("Get Ready!")
        lcd.cursor_pos = (1, 0)
        lcd.write_string("Shuffling Cups")
    
    
    shuffledCups = [1, 2, 3]
    remainingCups = {1, 2, 3}
    random.shuffle(shuffledCups)
    print(f"Shuffled cups: {shuffledCups}")

    cupToBeSorted = 0       # index of the cup that needs to be sorted
    currentCup = 1          # cup currently positioned in front of the actuator

    while cupToBeSorted < 3:
        if currentCup == shuffledCups[cupToBeSorted]:
            print(f"Cup {currentCup} pushed onto the display conveyor belt.")
            servomotor()
            print(f'before remove: {remainingCups}')
            remainingCups.remove(currentCup)
            print(f'after remove: {remainingCups}')
            displayDCMotor(cupToBeSorted == 0)
            cupToBeSorted += 1

        elif currentCup < shuffledCups[cupToBeSorted]:
            print("Conveyor belt moves forward.")
            shuffleDCMotor(isForward=True, desiredCup=shuffledCups[cupToBeSorted], currentCup=currentCup, remainingCups=remainingCups)
            currentCup = shuffledCups[cupToBeSorted]

        elif currentCup > shuffledCups[cupToBeSorted]:
            print("Conveyor belt moves backward.")
            shuffleDCMotor(isForward=False, desiredCup=shuffledCups[cupToBeSorted], currentCup=currentCup, remainingCups=remainingCups)
            currentCup = shuffledCups[cupToBeSorted]

    print("All cups sorted.")

    with lcd_lock:
        lcd.clear()
        lcd.write_string("Press Button To")
        lcd.cursor_pos = (1, 0)
        lcd.write_string("Enter Your Guess")
        time.sleep(2)
        lcd.clear()

    start_time = time.time()
    stop_event = threading.Event()
    timer_thread = threading.Thread(target=run_timer, args=(lcd, start_time, stop_event))
    timer_thread.daemon = True
    timer_thread.start()

    playersGuess = []
    correctCups = 0
    numberOfGuesses = 0

    while correctCups < 3:
        playersGuess = getUserGuess(picam2, lcd)

        if len(playersGuess) != 3:
            print("Guess invalid, try again.")
            continue

        numberOfGuesses += 1
        
        correctCups = sum(1 for i in range(len(shuffledCups)) if shuffledCups[i] == playersGuess[i])

        with lcd_lock:
            lcd.cursor_pos = (1, 0)
            lcd.write_string(f"Correct Cups: {correctCups} ")

        print(f"You got {correctCups} cups correct out of 3!")

    stop_event.set()
    timer_thread.join()

    total_time = int(time.time() - start_time)
    minutes = total_time // 60
    seconds = total_time % 60

    time.sleep(2)
    with lcd_lock:
        lcd.clear()
        lcd.write_string("Game Ended")
        time.sleep(2)
        lcd.clear()

        lcd.write_string(f"Time: {minutes:02}:{seconds:02}")
        lcd.cursor_pos = (1, 0)
        lcd.write_string(f"Guesses: {numberOfGuesses}")
        time.sleep(2)
        lcd.clear()


    print("Game ended!")
    print(f"You guessed the correct combinations with a total of {numberOfGuesses} guesses.")
    
def main():
    #GPIO CONFIGURATIONS
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(PB_PIN, GPIO.IN)  
    GPIO.setup(SERVO_PIN, GPIO.OUT)
    GPIO.setup(IR1_PIN, GPIO.IN)
    GPIO.setup(IR2_PIN, GPIO.IN)
    GPIO.setup(IR3_PIN, GPIO.IN)
    GPIO.setup(IN1_M1_PIN, GPIO.OUT)
    GPIO.setup(IN2_M1_PIN, GPIO.OUT)
    GPIO.setup(ENA_M1_PIN, GPIO.OUT)
    GPIO.setup(ENA_M2_PIN, GPIO.OUT)
    GPIO.setup(IN1_M2_PIN, GPIO.OUT)
    GPIO.setup(IN2_M2_PIN, GPIO.OUT)

    GPIO.output(IN1_M1_PIN, GPIO.LOW)
    GPIO.output(IN2_M1_PIN, GPIO.LOW)
    GPIO.output(IN1_M2_PIN, GPIO.LOW)
    GPIO.output(IN2_M2_PIN, GPIO.LOW)
    
    init_ir(IR1_PIN)
    init_ir(IR2_PIN)
    init_ir(IR3_PIN)
    
    pb_state[0] = GPIO.input(PB_PIN)
    
    PWM_M1_DC = GPIO.PWM(ENA_M1_PIN, 1000)
    PWM_M2_DC = GPIO.PWM(ENA_M2_PIN, 1000)
    PWM_M1_DC.start(50)
    PWM_M2_DC.start(50)

    lcd = CharLCD('PCF8574', 0x27, cols=16, rows=2)

    #CAMERA CONFIGURATIONS
    picam2 = Picamera2()

    video_config = picam2.create_preview_configuration(
        main={"format": "RGB888", "size": (320, 240)},
    )

    picam2.configure(video_config)

    try:
        while True:
            while GPIO.input(PB_PIN) == GPIO.LOW:
                with lcd_lock:
                    lcd.clear()
                    time.sleep(0.05)
                    lcd.write_string("Press Button to")
                    lcd.cursor_pos = (1, 0)
                    lcd.write_string("Start Game!")
                    time.sleep(0.15)
                    
            startGameLoop(picam2, lcd)

    except KeyboardInterrupt:
        print("Shutting down safely...")

        try:
            PWM_M1_DC.stop()
            PWM_M2_DC.stop()
        except:
            pass

        lcd.clear()
        GPIO.cleanup()

        print("Done. Goodbye!")

main()
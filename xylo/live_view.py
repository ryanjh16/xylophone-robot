"""Display the elbow camera while supplying fresh frames to the controller."""

from threading import Condition, Thread

import cv2 as cv
import numpy as np

from .contact_camera import open_webcam


class LiveView:
    def __init__(self, reference=None, reference_label="Saved light-blue hover"):
        self.cap = open_webcam()
        self.reference = reference
        self.reference_label = reference_label
        self.changed = Condition()
        self.frame = None
        self.sequence = 0
        self.running = True
        self.status = "Live camera - hover"
        self.points = None
        self.thread = Thread(target=self._stream, daemon=True)
        self.thread.start()

    def _stream(self):
        title = "Xylophone - live elbow camera"
        try:
            cv.namedWindow(title, cv.WINDOW_NORMAL)
            cv.resizeWindow(title, 900, 510)
            while self.running:
                ok, frame = self.cap.read()
                if not ok:
                    break
                with self.changed:
                    self.frame = frame
                    self.sequence += 1
                    self.changed.notify_all()
                    status, points = self.status, self.points
                picture = frame.copy()
                if points is not None:
                    for x, y in np.rint(points[:6]).astype(int).reshape(3, 2):
                        cv.drawMarker(picture, (x,y), (0,255,0), cv.MARKER_CROSS, 16, 2)
                    x, y, radius = np.rint(points[6:]).astype(int)
                    cv.circle(picture, (x,y), radius, (255,255,255), 2)
                cv.rectangle(picture, (0,0), (picture.shape[1],42), (22,22,22), -1)
                cv.putText(picture, status, (12,29), cv.FONT_HERSHEY_SIMPLEX, 0.72, (255,255,255), 2, cv.LINE_AA)
                if self.reference is not None:
                    saved = cv.resize(self.reference, (picture.shape[1], picture.shape[0]))
                    cv.putText(saved, self.reference_label, (12,29), cv.FONT_HERSHEY_SIMPLEX, 0.72, (255,255,255), 2, cv.LINE_AA)
                    picture = np.hstack((picture, saved))
                cv.imshow(title, picture)
                if cv.waitKey(1) == 27 or cv.getWindowProperty(title, cv.WND_PROP_VISIBLE) < 1:
                    break
        finally:
            self.cap.release()
            cv.destroyAllWindows()
            with self.changed:
                self.running = False
                self.changed.notify_all()

    def read(self):
        with self.changed:
            seq = self.sequence
            if not self.changed.wait_for(lambda: self.sequence > seq or not self.running, timeout=3):
                raise ValueError("The live camera stopped producing frames.")
            if not self.running:
                raise ValueError("The live camera window was closed.")
            return True, self.frame.copy()

    def label(self, message, observation=None):
        with self.changed:
            self.status = message
            self.points = observation

    def release(self):
        with self.changed:
            self.running = False
            self.changed.notify_all()
        self.thread.join(timeout=3)
